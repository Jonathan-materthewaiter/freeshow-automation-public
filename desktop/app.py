#!/usr/bin/python3
"""FreeShow Sync - local, synthetic-source mobile desktop test app."""
import ipaddress
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
from datetime import date, datetime
from pathlib import Path

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
from gi.repository import Gdk, Gio, GLib, Gtk

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.export_history import atomic_write, canonical
from backend.github_beta import prepare_read_key, repo_name, scoped_directory
from desktop import launcher
from desktop.event_list import visible_events
from desktop.make_test_source import LOCATIONS
from desktop.qr import matrix
from scripts.freeshow_sync import FreeShow, cached_project, refresh_cache, sync_project

APP_ID = 'org.freeshow.SyncTest'
DATA = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'freeshow-sync-test'
SOURCE = Path(__file__).resolve().parent / 'source'
CACHE = DATA / 'cache' / 'beta'


def lan_addresses():
    interfaces = json.loads(subprocess.check_output(['ip', '-j', '-4', 'addr', 'show', 'up', 'scope', 'global'], timeout=5))
    result = []
    for interface in interfaces:
        flags = interface.get('flags', [])
        if 'LOWER_UP' not in flags or 'POINTOPOINT' in flags or interface['ifname'].startswith(('docker', 'veth', 'br-', 'virbr', 'tailscale', 'tun', 'tap', 'wg')):
            continue
        for entry in interface.get('addr_info', []):
            address = ipaddress.ip_address(entry['local'])
            if not (address.is_loopback or address.is_link_local or address.is_multicast or address.is_unspecified):
                result.append((interface['ifname'], str(address)))
    return sorted(set(result))


def label(text, css=None):
    widget = Gtk.Label(label=text, xalign=0, wrap=True)
    if css:
        widget.add_css_class(css)
    return widget


def port_input(value):
    widget = Gtk.SpinButton.new_with_range(1, 65535, 1)
    widget.set_value(value)
    return widget


class SyncWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title='FreeShow Sync · Test')
        self.set_default_size(980, 740)
        DATA.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.preferences = {}
        try:
            self.preferences = json.loads((DATA / 'settings.json').read_text())
        except (OSError, ValueError):
            pass
        self.active_source = 'beta' if self.preferences.get('source') == 'beta' else 'test'
        self.beta_repo = self.preferences.get('beta_repo', '')
        self.test_selected = self.preferences.get('locations', LOCATIONS)
        self.beta_selected = self.preferences.get('beta_locations', [])
        self.cache = self.cache_directory()
        self.busy = False
        self.launch_deadline = 0
        self.launch_error = None
        self.events = []
        self.rows = {}
        self.qr_matrix = []
        self.addresses = []
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        for edge in ('top', 'bottom', 'start', 'end'):
            getattr(root, 'set_margin_' + edge)(20)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        scroll.set_child(root)
        self.set_child(scroll)
        heading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        heading.append(label('FreeShow Sync', 'title-1'))
        source_row = Gtk.Box(spacing=10)
        source_row.append(label('Quelle'))
        self.source_choice = Gtk.DropDown(model=Gtk.StringList.new(['Test · Beispieldaten', 'Beta (GitHub)']))
        self.source_choice.set_selected(1 if self.active_source == 'beta' else 0)
        source_row.append(self.source_choice)
        self.setup_button = Gtk.Button(label='Beta einrichten')
        self.setup_button.connect('clicked', self.setup_beta)
        source_row.append(self.setup_button)
        heading.append(source_row)
        self.source_banner = label('', 'test-source')
        heading.append(self.source_banner)
        self.update_source_banner()
        heading.append(label('Gottesdienste vorbereiten, offline verfügbar halten und in FreeShow öffnen.', 'dim-label'))
        root.append(heading)
        launch_row = Gtk.Box(spacing=12, valign=Gtk.Align.CENTER)
        self.start_button = Gtk.Button(label='FreeShow starten')
        self.start_button.add_css_class('suggested-action')
        self.start_button.connect('clicked', self.start_freeshow)
        launch_row.append(self.start_button)
        self.launch_status = label('FreeShow wird geprüft …', 'dim-label')
        self.launch_status.set_hexpand(True)
        launch_row.append(self.launch_status)
        self.start_on_open = Gtk.CheckButton(label='FreeShow beim Öffnen starten', active=self.preferences.get('start_freeshow', False) is True)
        self.start_on_open.connect('toggled', self.start_preference_changed)
        launch_row.append(self.start_on_open)
        root.append(launch_row)
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        root.append(content)
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9, hexpand=True)
        content.append(main)
        main.append(label('1. Standorte auswählen', 'title-3'))
        self.location_buttons = []
        self.location_row = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=10, row_spacing=2, min_children_per_line=1, max_children_per_line=3)
        main.append(self.location_row)
        self.offline = Gtk.CheckButton(label='Offline-Modus · lokal gespeicherte Gottesdienste verwenden')
        self.offline.connect('toggled', self.offline_changed)
        main.append(self.offline)
        self.sync_button = Gtk.Button(label='Jetzt synchronisieren')
        self.sync_button.add_css_class('suggested-action')
        self.sync_button.connect('clicked', self.synchronize)
        main.append(self.sync_button)
        self.last_sync = label('Letzte Synchronisation: noch keine', 'dim-label')
        main.append(self.last_sync)
        status_row = Gtk.Box(spacing=10)
        self.spinner = Gtk.Spinner()
        status_row.append(self.spinner)
        self.status = label('Bereit. Bitte Standorte synchronisieren.')
        self.status.set_hexpand(True)
        status_row.append(self.status)
        main.append(status_row)
        main.append(Gtk.Separator())
        main.append(label('2. Gottesdienst auswählen', 'title-3'))
        filters = Gtk.Box(spacing=0)
        filters.add_css_class('linked')
        self.upcoming_toggle = Gtk.ToggleButton(label='Kommende (inkl. heute)', active=True)
        self.archive_toggle = Gtk.ToggleButton(label='Archiv · vergangene')
        self.archive_toggle.set_group(self.upcoming_toggle)
        filters.append(self.upcoming_toggle)
        filters.append(self.archive_toggle)
        main.append(filters)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.list.add_css_class('boxed-list')
        self.list.connect('row-selected', lambda *_: self.update_controls())
        list_scroll = Gtk.ScrolledWindow(min_content_height=130, max_content_height=190, propagate_natural_height=True, vexpand=True)
        list_scroll.set_child(self.list)
        main.append(list_scroll)
        self.empty = label('Keine Gottesdienste im Cache.', 'dim-label')
        main.append(self.empty)
        main.append(label('FreeShow-API-Passwort'))
        self.password = Gtk.PasswordEntry(show_peek_icon=True, placeholder_text='Passwort aus FreeShow')
        main.append(self.password)
        api_row = Gtk.Box(spacing=8)
        api_row.append(label('Lokaler API-Port'))
        self.api_port = port_input(self.preferences.get('api_port', 5506))
        api_row.append(self.api_port)
        self.api_port.connect('value-changed', lambda *_: self.update_launcher_status())
        main.append(api_row)
        main.append(label('FreeShow-Basisport 5505 → REST-Port 5506', 'dim-label'))
        self.open_button = Gtk.Button(label='In FreeShow öffnen')
        self.open_button.add_css_class('suggested-action')
        self.open_button.connect('clicked', self.open_project)
        self.archive_toggle.connect('toggled', lambda *_: self.populate_list())
        main.append(self.open_button)
        main.append(label('FreeShow muss geöffnet sein. Vor Beginn des Gottesdienstes alle Ausgaben stoppen.', 'dim-label'))

        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, width_request=300)
        content.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        content.append(side)
        side.append(label('Fernbedienung', 'title-2'))
        side.append(label('In FreeShow unter Einstellungen → Verbindungen die Remote aktivieren und ein Passwort setzen. Das Handy muss im selben LAN sein.'))
        self.remote_ready = Gtk.CheckButton(label='Remote mit Passwort aktiviert')
        self.remote_ready.connect('toggled', self.update_qr)
        side.append(self.remote_ready)
        side.append(label('Netzwerkschnittstelle'))
        self.address_model = Gtk.StringList.new([])
        self.interface = Gtk.DropDown(model=self.address_model, enable_search=True)
        self.interface.connect('notify::selected', self.update_qr)
        side.append(self.interface)
        refresh = Gtk.Button(label='Netzwerk neu suchen')
        refresh.connect('clicked', self.refresh_addresses)
        side.append(refresh)
        port_row = Gtk.Box(spacing=8)
        port_row.append(label('Remote-Port'))
        self.remote_port = port_input(self.preferences.get('remote_port', 5510))
        self.remote_port.connect('value-changed', self.update_qr)
        port_row.append(self.remote_port)
        side.append(port_row)
        self.qr = Gtk.Image(halign=Gtk.Align.CENTER, pixel_size=230)
        self.qr.set_size_request(230, 230)
        side.append(self.qr)
        self.qr_link = Gtk.Label(label='', wrap=True, selectable=True, xalign=0)
        side.append(self.qr_link)
        side.append(label('Der QR-Code enthält nur die lokale Remote-Adresse. Das Remote-Passwort wird am Handy eingegeben.', 'dim-label'))
        self.connect('close-request', self.close_requested)
        self.refresh_addresses()
        self.load_cache()
        self.source_choice.connect('notify::selected', self.source_changed)
        self.update_launcher_status()
        self.launch_timer = GLib.timeout_add_seconds(2, self.update_launcher_status)
        if self.start_on_open.get_active():
            GLib.idle_add(self.start_freeshow)

    def update_launcher_status(self):
        if hasattr(self, 'list_day') and self.list_day != date.today() and not self.busy:
            self.populate_list()
        process_running = launcher.running()
        reachable = launcher.api_reachable(self.api_port.get_value_as_int())
        if process_running or reachable:
            self.launch_deadline = 0
            self.launch_error = None
            if process_running:
                message = 'FreeShow läuft · API-Port ' + ('erreichbar' if reachable else 'nicht erreichbar')
            else:
                message = 'API-Port erreichbar · FreeShow-Prozess nicht erkannt'
        elif self.launch_deadline > time.monotonic():
            message = 'FreeShow startet …'
        else:
            if self.launch_deadline:
                self.launch_deadline = 0
                self.launch_error = 'FreeShow konnte nicht gestartet werden oder antwortet noch nicht.'
            message = self.launch_error or 'FreeShow nicht erreichbar'
        self.start_button.set_sensitive(not (process_running or reachable or self.launch_deadline))
        self.launch_status.set_text(message)
        return True

    def start_freeshow(self, *_):
        self.update_launcher_status()
        if not self.start_button.get_sensitive():
            return False
        self.launch_error = None
        self.launch_deadline = time.monotonic() + 30
        try:
            launcher.launch()
        except (OSError, GLib.Error) as error:
            self.launch_deadline = 0
            self.launch_error = str(error)
        self.update_launcher_status()
        return False

    def start_preference_changed(self, *_):
        self.save_preferences()

    def cache_directory(self):
        if self.active_source == 'test':
            return CACHE
        if not self.beta_repo:
            return None
        try:
            return scoped_directory(DATA / 'cache' / 'github-beta', self.beta_repo)
        except ValueError:
            return None

    def update_source_banner(self):
        if self.active_source == 'test':
            self.source_banner.set_text('TESTQUELLE · Synthetische Gottesdienste')
        else:
            self.source_banner.set_text('BETA · Freigegebene Gottesdienste (GitHub)')

    def remember_locations(self):
        if self.active_source == 'test':
            self.test_selected = self.selected_locations()
        else:
            self.beta_selected = self.selected_locations()

    def set_locations(self, locations):
        selected = self.test_selected if self.active_source == 'test' else self.beta_selected
        while self.location_row.get_first_child():
            self.location_row.remove(self.location_row.get_first_child())
        self.location_buttons = []
        for location in locations:
            check = Gtk.CheckButton(label=location, active=location in selected)
            check.connect('toggled', self.location_changed)
            self.location_row.append(check)
            self.location_buttons.append(check)

    def source_changed(self, *_):
        self.remember_locations()
        self.active_source = 'beta' if self.source_choice.get_selected() == 1 else 'test'
        self.cache = self.cache_directory()
        self.offline.set_active(False)
        self.update_source_banner()
        self.upcoming_toggle.set_active(True)
        self.status.set_text('Quelle gewechselt. Bitte Standorte synchronisieren.')
        self.load_cache()
        self.save_preferences()

    def setup_beta(self, *_):
        dialog = Gtk.Dialog(title='Beta (GitHub) einrichten', transient_for=self, modal=True)
        dialog.add_button('Schließen', Gtk.ResponseType.CLOSE)
        box = dialog.get_content_area()
        box.set_spacing(12)
        for edge in ('top', 'bottom', 'start', 'end'):
            getattr(box, 'set_margin_' + edge)(16)
        box.append(label('Privates Repository ausschließlich für freigegebene Beta-Exporte'))
        repository = Gtk.Entry(text=self.beta_repo, placeholder_text='Besitzer/Repository')
        box.append(repository)
        confirm = Gtk.CheckButton(label='Dieses Repository ist privat und enthält ausschließlich freigegebene Beta-Exporte.')
        box.append(confirm)
        button = Gtk.Button(label='Lokalen Leseschlüssel erstellen / anzeigen')
        box.append(button)
        result = label('Der private Schlüssel bleibt auf diesem Rechner.')
        box.append(result)
        public_key = Gtk.Entry(editable=False, placeholder_text='Öffentlicher Schlüssel')
        box.append(public_key)
        copy = Gtk.Button(label='Öffentlichen Schlüssel kopieren', sensitive=False)
        copy.connect('clicked', lambda *_: Gdk.Display.get_default().get_clipboard().set(public_key.get_text()))
        box.append(copy)
        link = Gtk.LinkButton(label='GitHub: Deploy keys', uri='https://github.com', sensitive=False)
        box.append(link)
        box.append(label('Auf GitHub unter Settings → Deploy keys einen Schlüssel hinzufügen. „Allow write access“ ausgeschaltet lassen. Danach in der Beta-Quelle synchronisieren.', 'dim-label'))
        def prepare(*_):
            if not confirm.get_active():
                result.set_text('Bitte die ausschließliche Verwendung des privaten Beta-Export-Repositorys bestätigen.')
                return
            try:
                name = repo_name(repository.get_text().strip())
                _, public = prepare_read_key(DATA / 'keys', name)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                result.set_text('Schlüssel konnte nicht eingerichtet werden. ' + (str(error) if isinstance(error, ValueError) else 'Lokale SSH-Einrichtung prüfen.'))
                return
            if name.casefold() != self.beta_repo.casefold():
                self.remember_locations()
                self.beta_repo = name
                self.beta_selected = []
                if self.active_source == 'beta':
                    self.cache = self.cache_directory()
                    self.load_cache()
                self.save_preferences()
            public_key.set_text(public)
            copy.set_sensitive(True)
            link.set_uri('https://github.com/' + name + '/settings/keys')
            link.set_sensitive(True)
            result.set_text('Öffentlicher Leseschlüssel bereit. GitHub-Berechtigung einmalig hinzufügen.')
        button.connect('clicked', prepare)
        dialog.connect('response', lambda widget, _: widget.destroy())
        dialog.present()

    def selected_locations(self):
        return [check.get_label() for check in self.location_buttons if check.get_active()]

    def save_preferences(self):
        self.remember_locations()
        atomic_write(DATA / 'settings.json', canonical({'locations': self.test_selected, 'beta_locations': self.beta_selected,
                      'source': self.active_source, 'beta_repo': self.beta_repo,
                      'api_port': self.api_port.get_value_as_int(), 'remote_port': self.remote_port.get_value_as_int(),
                      'start_freeshow': self.start_on_open.get_active()}))

    def close_requested(self, *_):
        if self.busy:
            self.status.set_text('Bitte laufenden Vorgang abwarten.')
            return True
        self.save_preferences()
        GLib.source_remove(self.launch_timer)
        return False

    def location_changed(self, *_):
        if hasattr(self, 'list'):
            self.populate_list()
            self.save_preferences()

    def offline_changed(self, *_):
        if self.offline.get_active():
            self.status.set_text('Offline-Modus aktiv · gespeicherte Gottesdienste verwenden.')
        else:
            self.status.set_text('Bereit für eine neue Synchronisation.')
        self.update_controls()

    def update_controls(self):
        if not hasattr(self, 'open_button'):
            return
        discovery = self.active_source == 'beta' and not self.location_buttons
        self.sync_button.set_label('Standorte laden' if discovery else 'Jetzt synchronisieren')
        self.sync_button.set_sensitive(not self.busy and not self.offline.get_active() and (discovery or bool(self.selected_locations())))
        self.source_choice.set_sensitive(not self.busy)
        self.setup_button.set_sensitive(not self.busy)
        self.open_button.set_sensitive(not self.busy and self.list.get_selected_row() is not None)
        for check in self.location_buttons:
            check.set_sensitive(not self.busy)
        self.offline.set_sensitive(not self.busy)
        self.list.set_sensitive(not self.busy)
        self.upcoming_toggle.set_sensitive(not self.busy)
        self.archive_toggle.set_sensitive(not self.busy)
        self.password.set_sensitive(not self.busy)
        self.api_port.set_sensitive(not self.busy)

    def load_cache(self):
        locations = LOCATIONS if self.active_source == 'test' else []
        self.last_sync.set_text('Letzte Synchronisation: noch keine')
        try:
            if self.cache is None:
                raise FileNotFoundError()
            file = self.cache / 'manifest.json'
            manifest = json.loads(file.read_text())
            if manifest.get('environment') != 'beta' or manifest.get('schema') != 1:
                raise ValueError('Falscher Testcache')
            self.events = list(manifest['events'].values())
            if self.active_source == 'beta':
                locations = manifest.get('available_locations', sorted({event['location'] for event in self.events}))
            stamp = datetime.fromtimestamp(file.stat().st_mtime).strftime('%d.%m.%Y · %H:%M')
            self.last_sync.set_text('Letzte Synchronisation: ' + stamp)
        except FileNotFoundError:
            self.events = []
        except (OSError, ValueError, KeyError) as error:
            self.events = []
            self.status.set_text('Cache konnte nicht geladen werden: ' + str(error))
        self.set_locations(locations)
        self.populate_list()

    def populate_list(self):
        while self.list.get_first_child():
            self.list.remove(self.list.get_first_child())
        self.rows.clear()
        locations = self.selected_locations()
        archive = self.archive_toggle.get_active()
        self.list_day = date.today()
        events = visible_events(self.events, locations, archive, self.list_day)
        for event in events:
            day = datetime.fromisoformat(event['date']).strftime('%d.%m.%Y')
            row = Gtk.ListBoxRow()
            item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            for edge in ('top', 'bottom', 'start', 'end'):
                getattr(item, 'set_margin_' + edge)(10)
            item.append(label(f"{day}   ·   {event['time']} Uhr", 'heading'))
            item.append(label(event['location']))
            row.set_child(item)
            self.list.append(row)
            self.rows[row] = event
        if not locations:
            self.empty.set_text('Bitte mindestens einen Standort auswählen.')
        elif not self.events:
            self.empty.set_text('Keine Gottesdienste im Cache.')
        elif archive:
            self.empty.set_text('Keine vergangenen Gottesdienste an den ausgewählten Standorten.')
        else:
            self.empty.set_text('Keine kommenden Gottesdienste an den ausgewählten Standorten. Vergangene Termine findest du im Archiv.')
        self.empty.set_visible(not events)
        self.update_controls()

    def run_job(self, message, work, done):
        self.busy = True
        self.spinner.start()
        self.status.set_text(message)
        self.update_controls()
        def worker():
            try:
                result, error = work(), None
            except (OSError, ValueError, KeyError, TypeError, StopIteration, subprocess.SubprocessError) as exc:
                result, error = None, exc
            GLib.idle_add(finish, result, error)
        def finish(result, error):
            self.busy = False
            self.spinner.stop()
            done(result, error)
            self.update_controls()
            return False
        threading.Thread(target=worker, daemon=True).start()

    def synchronize(self, *_):
        locations = self.selected_locations()
        self.remember_locations()
        if self.active_source == 'beta' and not self.beta_repo:
            self.status.set_text('Bitte zuerst die private Beta-Quelle einrichten.')
            self.setup_beta()
            return
        discovery = self.active_source == 'beta' and not self.location_buttons
        cache = self.cache
        def progress(number, total):
            GLib.idle_add(self.status.set_text, f'Gottesdienst {number} von {total} wird geprüft …')
        def work():
            if self.active_source == 'test':
                source = {'local_fixture': str(SOURCE)}
            else:
                source, _ = prepare_read_key(DATA / 'keys', self.beta_repo)
            return refresh_cache(source, cache, 'beta', locations, progress)
        def done(result, error):
            if error:
                self.offline.set_active(True)
                self.load_cache()
                detail = str(error) if isinstance(error, ValueError) else 'Verbindung und Leseberechtigung prüfen.'
                self.status.set_text('Quelle nicht verfügbar oder ungültig. Offline-Cache bleibt erhalten. ' + detail)
            else:
                self.load_cache()
                count = sum(event['location'] in locations for event in self.events)
                self.status.set_text('Standorte geladen. Bitte auswählen und synchronisieren.' if discovery and self.location_buttons else
                                     'Keine freigegebenen Gottesdienste in der Quelle.' if discovery else
                                     f'{count} Gottesdienste geprüft und offline gespeichert.')
        self.run_job('Quelle wird geladen …', work, done)

    def open_project(self, *_):
        row = self.list.get_selected_row()
        if row not in self.rows:
            return
        event = self.rows[row]
        password = self.password.get_text()
        if not password:
            self.status.set_text('Bitte zuerst das lokale FreeShow-API-Passwort eingeben.')
            return
        port = self.api_port.get_value_as_int()
        self.save_preferences()
        def work():
            payload = cached_project(self.cache, event)
            api = FreeShow(port, password)
            api.wait_ready()
            return sync_project(api, payload, 'desktop-test' if self.active_source == 'test' else 'beta', select=True)
        def done(result, error):
            if isinstance(error, urllib.error.HTTPError) and error.code in (401, 403):
                self.status.set_text('FreeShow hat den API-Zugriff abgelehnt. Bitte Passwort prüfen.')
            elif error:
                self.status.set_text(str(error) if isinstance(error, ValueError) else 'FreeShow konnte den Gottesdienst nicht öffnen: ' + str(error))
            else:
                self.status.set_text('Gottesdienst in FreeShow geöffnet.' + (' Bereits vorhanden.' if result[1] else ''))
        self.run_job('FreeShow wird geprüft und vorbereitet …', work, done)

    def refresh_addresses(self, *_):
        try:
            self.addresses = lan_addresses()
        except (OSError, ValueError, subprocess.SubprocessError):
            self.addresses = []
        labels = ['Bitte Netzwerk auswählen'] + [f'{name} · {address}' for name, address in self.addresses]
        self.address_model.splice(0, self.address_model.get_n_items(), labels)
        self.interface.set_selected(1 if len(self.addresses) == 1 else 0)
        self.update_qr()

    def update_qr(self, *_):
        if not hasattr(self, 'qr'):
            return
        self.qr_matrix = []
        index = self.interface.get_selected() - 1
        if not self.addresses:
            message = 'Keine LAN-Adresse gefunden. Netzwerk prüfen.'
        elif index < 0 or index >= len(self.addresses):
            message = 'Bitte die Netzwerkschnittstelle des Handys auswählen.'
        elif not self.remote_ready.get_active():
            message = 'Bitte zuerst die passwortgeschützte Remote aktivieren.'
        else:
            message = f'http://{self.addresses[index][1]}:{self.remote_port.get_value_as_int()}'
            self.qr_matrix = matrix(message)
        self.qr_link.set_text(message)
        if not self.qr_matrix:
            self.qr.clear()
            return
        size = len(self.qr_matrix)
        scale = max(1, 230 // (size + 8))
        extent = (size + 8) * scale
        white, black = bytes([255, 255, 255, 255]), bytes([0, 0, 0, 255])
        pixels = bytearray()
        for row in range(-4, size + 4):
            line = b''.join((black if 0 <= row < size and 0 <= col < size and self.qr_matrix[row][col] else white) * scale
                            for col in range(-4, size + 4))
            pixels.extend(line * scale)
        texture = Gdk.MemoryTexture.new(extent, extent, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(pixels), extent * 4)
        self.qr.set_from_paintable(texture)


class Application(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        window = self.get_active_window()
        if window is None:
            css = Gtk.CssProvider()
            css.load_from_data(b'.test-source { background: #e6a23c; color: #281a05; padding: 8px; border-radius: 6px; font-weight: bold; }')
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            window = SyncWindow(self)
        window.present()


if __name__ == '__main__':
    Application().run(sys.argv)
