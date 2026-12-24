# Beta-GitHub-Sync

Die Beta gibt einzelne, ausdrücklich ausgewählte Gottesdienste aus dem bestätigten Kalender frei. Datum, Uhrzeit und Standort stammen serverseitig aus dem bestätigten Termin, die Kalender-ID bleibt stabil. Mehrere Gottesdienste am selben Tag sind unabhängige Events. Jede Freigabe schreibt eine neue unveränderliche Revision und aktualisiert das Beta-Manifest. Die bestehende Datumsdatei und bisherige Exportabläufe werden durch diesen Freigabevorgang nicht verändert.

## Repository und Berechtigungen

Ein neues privates GitHub-Repository ausschließlich für freigegebene Beta-Exporte, mit README auf `main`, verwenden. GitHub-Deploy-Keys haben Zugriff auf das gesamte Repository und seine Historie. Kein bestehendes Repository mit Liedern, anderen Gemeindedaten oder Produktionsdateien verwenden. Siehe [GitHub Deploy-Keys](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys).

- Beta-Dienst: eigener Schreib-Deploy-Key, privat auf dem VPS, ausschließlich für dieses Repository.
- Jeder Laptop: eigener Leseschlüssel, lokal über die Desktop-App erzeugt. GitHub-Option „Allow write access“ ausgeschaltet lassen.
- Beide Verbindungen prüfen den [veröffentlichten GitHub-Hostschlüssel](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints). Der private Schlüssel darf nie in Git oder das Paket gelangen.

## Beta-Konfiguration

Nur die Beta-Runtime erhält diese Umgebungsvariablen, nachdem das gesonderte Repository bereit ist und die Schreibberechtigung ausdrücklich erteilt wurde. Die tatsächlichen Werte gehören in die private Dienstkonfiguration, beispielsweise:

```ini
FREESHOW_BETA_EXPORT_REPOSITORY=OWNER/DEDICATED_PRIVATE_BETA_REPO
FREESHOW_BETA_EXPORT_KEY=/var/lib/freeshow-beta-sync/github-write-ed25519
FREESHOW_BETA_EXPORT_STATE_DIR=/var/lib/freeshow-beta-sync
```

Das dedizierte Zustandsverzeichnis außerhalb des Anwendungscode-Checkouts muss für den Beta-Dienst les- und schreibbar sein. Der private SSH-Schlüssel benötigt Datei-Modus 0600. Die Beta verwendet bei jeder Freigabe einen temporären flachen Clone, prüft die erlaubten Datenpfade, sperrt konkurrierende lokale Publisher und pusht nur den neuen Manifest-/Projekt-Commit als normalen Fast-Forward, niemals erzwungen. Bei einem Git-Fehler wird die Freigabe nicht als erfolgreich angezeigt. Der vorhandene bestätigte Kalender wird nicht verändert. Die Beta-Weboberfläche zeigt **Für Beta-Sync freigeben** nur bei konfiguriertem Beta-Dienst; zuerst das konkrete Ereignis aus dem Kalender wählen. Für frei geplante Veranstaltungen kann ein Termin im Kalender manuell ergänzt und bestätigt werden.

Der Desktop-Client lädt über den lokalen Leseschlüssel die aktuelle Manifestrevision und die ausgewählten Standorte, prüft deren SHA-256 und öffnet einen konkreten Gottesdienst in FreeShow. Einrichtung und Tests siehe [desktop/README.md](desktop/README.md).

## Reproduzierbare isolierte Abnahme

```sh
python3 tests/make_beta_sync_fixture.py /tmp/synthetic-beta-example
```

Erzeugt einen lokalen synthetischen Git-Datenstand per `/api/save`. Prüft fehlende Freigabe, Datum, Produktionssperre, zwei gleichzeitige Termine und Versionshistorie, Erhalt eines bestehenden Exports und rein lesenden Sync. Für den vollständigen Pakettest:

```sh
FREESHOW_TEST_DEB="$PWD/dist/freeshow-sync-test_0.2.0_all.deb" \
FREESHOW_TEST_BINARY=/pfad/zur/entpackten/freeshow \
FREESHOW_TEST_XVFB=/usr/bin/Xvfb \
NODE_PATH=/pfad/zu/node_modules \
dbus-run-session -- node desktop/test_beta_packaged_app.cjs
```

Der Pakettest verwendet eine lokale Git-Quelle und keine echte GitHub-Berechtigung. Er bestätigt die einmalige Schlüsselerstellung in der Oberfläche, Standortkatalog, ausgewählte Revision, getrennten Cache, Offline-Import in FreeShow 1.6.8 mit unveränderter Reihenfolge, Erhalt eines bestehenden Testprojekts und unveränderten Git-Branch nach dem Client-Abruf. Die echte Freigabe an GitHub und der Beta-Server werden separat nach Berechtigung und Konfiguration geprüft.
