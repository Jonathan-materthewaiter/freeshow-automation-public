# FreeShow Sync (Test)

Mobile Desktop-Testapp für Ubuntu mit FreeShow 1.6.8. Die vier mitgelieferten Gottesdienste sind frei erfunden. Zwei Veranstaltungen finden gleichzeitig an verschiedenen Teststandorten statt. Die App trennt die mitgelieferte Testquelle und die optionale Quelle Beta (GitHub) samt Offline-Caches. Die Beta-Quelle bleibt bis zur einmaligen lokalen Einrichtung unverbunden.

## Installation und erste Benutzung

1. Das `.deb` öffnen und über die Softwareverwaltung installieren. Alternativ `sudo apt install /absoluter/pfad/freeshow-sync-test_0.2.2_all.deb` ausführen. Die Installation verwendet die normalen Ubuntu-Pakete als Abhängigkeiten. Eine eigene Python-Umgebung ist nicht erforderlich.
2. Im Anwendungsmenü **FreeShow Sync (Test)** öffnen. Ein oder mehrere Teststandorte auswählen und **Jetzt synchronisieren** klicken. Die Liste enthält anschließend die dort gespeicherten Testgottesdienste. Der Offline-Modus verwendet den zuletzt erfolgreich gespeicherten Cache.
3. **FreeShow starten** anklicken. Optional **FreeShow beim Öffnen starten** aktivieren. Diese Einstellung ist zunächst ausgeschaltet und bleibt beim nächsten App-Start gespeichert. Die App zeigt den Prozess- und API-Port-Status an und lässt FreeShow beim eigenen Schließen weiterlaufen. Unter Einstellungen → Verbindungen den Companion-/REST-API-Zugang mit einem eigenen Passwort aktivieren. Der standardmäßige Basisport ist **5505** und der REST-Port **5506**. Abweichenden Port gegebenenfalls in der App einstellen. Die App nutzt ausschließlich `127.0.0.1`; FreeShows eigener API-Listener muss am Rechner auf lokalen Zugriff eingeschränkt werden. Die App richtet keine Netzwerk- oder Firewallfreigabe ein.
4. FreeShow-Ausgaben und Audio vor dem Öffnen beenden. Im Sync-Fenster einen konkreten Gottesdienst auswählen, das lokale API-Passwort eingeben und **In FreeShow öffnen** klicken. Die Testprojekte werden im FreeShow-Projektbestand separat angelegt und ausgewählt. Wiederholtes Öffnen eines unveränderten Projekts verwendet das vorhandene Projekt. Eine Präsentation wird dabei nicht gestartet.
5. Für die Handy-Fernbedienung in FreeShow unter Einstellungen → Verbindungen **Remote** aktivieren und ein eigenes Remote-Passwort setzen. Im Sync-Fenster die Aktivierung bestätigen. Die LAN-Schnittstelle des Handys auswählen, falls mehrere verbunden sind. Standardmäßig verwendet FreeShow für Remote den Port **5510**. Den sichtbaren QR-Code scannen und das Remote-Passwort direkt im Browser des Handys eingeben. Handy und Rechner müssen sich im selben LAN befinden. Der QR-Code enthält nur `http://LAN-IP:Remote-Port`.

Die Standortauswahl und Ports bleiben lokal unter `$XDG_DATA_HOME/freeshow-sync-test` (Standard `~/.local/share/freeshow-sync-test`) gespeichert. Das API-Passwort wird nur im Arbeitsspeicher verwendet. Offline-Exporte und Manifest bleiben dort ebenfalls erhalten. Die Sync-App startet ausschließlich auf Klick und benötigt keinen Hintergrunddienst.

## Paket reproduzieren

Vom Repository-Stamm aus:

```sh
./desktop/build_deb.sh
```

Das Paket liegt in `dist/freeshow-sync-test_0.2.2_all.deb`. Optional kann ein anderer Ausgabeort übergeben werden. `dpkg-deb`, Python 3 und die üblichen Shell-Werkzeuge genügen zum Bauen. Zum Laufen werden GTK 4, PyGObject, `libqrencode4` und `iproute2` aus Ubuntu verwendet. Das Paket enthält Python-Quellcode, eine vollständig synthetische Manifestquelle und einen Anwendungsmenü-Eintrag. Der Paketbau hat einen festen Standardwert für `SOURCE_DATE_EPOCH` und normalisiert die synthetischen Veröffentlichungszeitpunkte. Eine echte Git-Quelle wird erst nach gesonderter Konfiguration und Freigabe angeschlossen.

## Gemeinsamer Sync-Kern

Die Desktop-App nutzt `scripts/freeshow_sync.py`. Der Standortfilter lädt nur die aktuellen freigegebenen Versionen der ausgewählten Standorte, behält andere vorher heruntergeladene Standorte im Manifest und lässt Dateien früherer Versionen im Cache. Die Prüfsumme wird vor dem Öffnen erneut geprüft. Testprojekte erhalten einen eigenen `desktop-test`-Namensraum. Der API-Kern prüft vorhandene Projekte und Shows und verweigert abweichende Bestandsdaten. Die native `get_cleared`-Abfrage prüft sämtliche relevanten aktiven Ausgaben, Audio, Overlays und Timer vor jedem schreibenden API-Aufruf. Die API hat keine atomare Projektsperre, daher soll der Vorgang vor einer Live-Präsentation erfolgen.

## Gezielter Pakettest

Der Test startet ein entpacktes `.deb` über dessen tatsächlichen Launcher, die offizielle FreeShow-1.6.8-Anwendung in separaten Xvfb-Anzeigen sowie eine D-Bus-Testsitzung. Er benutzt ausschließlich neue temporäre Anwendungsdaten und frei erfundene Gottesdienste. Die Testwerkzeuge sind Playwright, Xvfb, PyGObject/AT-SPI, Pillow, libXtst und libzbar. Es werden keine Produktionsdaten gelesen.

```sh
FREESHOW_TEST_DEB="$PWD/dist/freeshow-sync-test_0.2.2_all.deb" \
FREESHOW_TEST_BINARY=/pfad/zur/entpackten/freeshow \
FREESHOW_TEST_XVFB=/usr/bin/Xvfb \
NODE_PATH=/pfad/zu/node_modules \
dbus-run-session -- node desktop/test_packaged_app.cjs
```

Geprüft sind die Auswahl mehrerer Standorte, das genaue Öffnen eines gleichzeitig stattfindenden Gottesdienstes aus dem Offline-Cache, wiederholtes Öffnen ohne Duplikat, Reihenfolge und Testfolien in FreeShow, Erhalt eines vorhandenen synthetischen Projekts, leere Ausgaben und die aus der sichtbaren App unabhängig dekodierte QR-Adresse.

Die Testausführung erfolgte auf Ubuntu 25.10 amd64 mit FreeShow 1.6.8. JP hat v0.1.0 auf Ubuntu 26.04 erfolgreich installiert und getestet. Der Zugriff mit einem physischen Handy wurde in der isolierten Testumgebung nicht geprüft. Der native Remote-Server wurde im isolierten Test nicht aktiviert. Medienpakete, der stationäre Modus und ein systemweiter Autostart gehören zu späteren Schritten.

## Startknopf (v0.1.1)

Der gezielte Pakettest nutzt einen synthetischen, über einen temporären Desktop-Eintrag startbaren Prozess und einen lokalen Test-Port. Er prüft das Starten auf Klick, Autostart standardmäßig aus und nach Aktivierung gespeichert, die Statusanzeige, Vermeidung einer zweiten Instanz, Weiterlaufen beim Schließen der Sync-App und Erhalt der Einstellungen und des Caches.

```sh
dbus-run-session -- python3 desktop/test_launcher.py dist/freeshow-sync-test_0.1.1_all.deb /usr/bin/Xvfb
```

## Beta (GitHub) – v0.2.0

In **Beta einrichten** den Namen des ausschließlich dafür angelegten privaten GitHub-Export-Repositorys eintragen und die ausschließliche Nutzung für Beta-Exporte bestätigen. Die App erzeugt einen eigenen lokalen ED25519-Schlüssel für dieses Repository. Den öffentlichen Schlüssel kopieren und über **GitHub: Deploy keys** als Deploy-Key mit ausgeschaltetem Schreibzugriff registrieren. Die App hinterlegt den [offiziellen GitHub-SSH-Hostschlüssel](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints), prüft ihn strikt und verwendet ausschließlich den eigenen Schlüssel. GitHub-Deploy-Keys gelten für das [gesamte Repository](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys); eine Trennung durch einzelne Ordner reicht daher für diese Datenfreigabe nicht aus.

Quelle **Beta (GitHub)** wählen, einmal **Standorte laden** drücken, die gewünschten Standorte markieren und synchronisieren. Anschließend den einzelnen Gottesdienst auswählen und wie gewohnt in FreeShow öffnen. Der Testcache und die Beta-Caches bleiben getrennt. GitHub-Repositorywechsel benutzen voneinander getrennte lokale Schlüssel und Cache-Verzeichnisse. Die Verbindung verwendet `git fetch` ohne Push. Bei einem fehlgeschlagenen Abruf bleibt der bisherige Cache erhalten. Der öffentliche Schlüssel darf geteilt werden, der private Schlüssel bleibt mit restriktiven Dateirechten lokal.

Die Paketprüfung `desktop/test_beta_packaged_app.cjs` verwendet ein synthetisches Git-Repository und einen ausschließlich im Test umgeleiteten fiktiven GitHub-URL. Die tatsächliche Beta-Freigabe in `/api/save` erzeugt die Testdaten. Die Test-App lädt die Standorte und öffnet die aktuelle Version offline in einer isolierten echten FreeShow-1.6.8-Instanz. Die echte GitHub-SSH-Berechtigung erfordert einmalig die Registrierung der beiden getrennten Deploy-Keys.

## Gottesdienstliste (v0.2.1)

Standardmäßig zeigt die App alle Gottesdienste ab dem heutigen Datum mit dem nächsten Termin zuerst, auch Gottesdienste, deren Uhrzeit heute bereits verstrichen ist. **Archiv · vergangene** zeigt ausschließlich ältere Veröffentlichungen mit dem jüngsten Datum und der jüngsten Uhrzeit oben. Beide Ansichten berücksichtigen die Standortwahl, bearbeiten dieselben Offline-Daten und lösen keinen automatischen Import aus. Ein Öffnen aus dem Archiv ist weiterhin bewusst per Klick möglich. Der Filter löscht keine GitHub-, FreeShow- oder Cache-Daten.

Gezielter Pakettest mit relativen synthetischen Testdaten:

```sh
dbus-run-session -- python3 desktop/test_event_archive.py dist/freeshow-sync-test_0.2.2_all.deb /usr/bin/Xvfb
```

## Gemeinsamer Sync-Schutz (v0.2.2)

In FreeShow 1.6.8 kann eine vollständig geleerte Ausgabe weiterhin ein Objekt mit Nullwerten und leeren Overlay-/Effektlisten zurückgeben. Die App erkennt diesen nachweislich leeren Zustand, sofern alle offiziellen Clear-Statusfelder wahr sind. Eine aktive Folie, Audio und Timer werden weiterhin blockiert. Im isolierten echten FreeShow-Test wurde der Import nach manuellem Clear sowie der Schutz vor Projektänderungen bei aktiver Folie, stummem Testaudio und Testtimer verifiziert.
