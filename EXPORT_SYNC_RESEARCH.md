# Export- und Sync-Forschung für FreeShow 1.6.8

## Empfehlung

Den Planner-Export auf ein unveränderliches, versioniertes Manifest umstellen und die lokalen FreeShow-Clients über den authentifizierten REST-Zugang befüllen. Der normale Betrieb benötigt damit weder ZIP-Entpacken noch einen manuellen Projektimport. Eine Produktivfreigabe erfordert noch die bewusste Einbindung der Event-ID in den Planer, die Bereitstellung des privaten Export-Manifests, die Einrichtung der lesenden GitHub-Schlüssel auf den Kirchen-PCs und eine Abnahme vor Ort.

## Dateiformat und Testbefunde

Die bisherige `/api/save`-Route schreibt pro Datum dieselbe Datei `services/<datum>.project`. Dadurch können sowohl zwei Gottesdienste am selben Tag als auch zwei Bearbeitungen desselben Gottesdienstes dieselbe Datei überschreiben. Das bisherige Archiv enthält `project.json`.

Die [FreeShow-Formatdokumentation](https://freeshow.app/docs/format-project) und die Import-/Exportimplementierung von [Version 1.6.8](https://github.com/ChurchApps/FreeShow/tree/v1.6.8/src/electron/data) unterscheiden reines `.project`-JSON von einem Medienarchiv mit `data.json`. Die echte isolierte 1.6.8-Installation hat das unkomprimierte JSON sowie ein Medien-ZIP importiert. Das Archiv mit `project.json` wurde abgelehnt. Die tatsächliche alte Exportdatei aus dem Planer wird im Integrationstest ebenfalls geprüft.

Der bisher im README erwähnte `Imports/Projects`-Autoimport und `scripts/sync_to_freeshow.py` sind im öffentlichen Checkout nicht vorhanden. Der Quellcode verwendet `Imports/Projects` als Zielordner für importierte Medien. Es gibt außerdem einen Downloads-Watcher, dessen Projektimport eine Bestätigung im UI erfordert ([Watcher](https://github.com/ChurchApps/FreeShow/blob/v1.6.8/src/electron/utils/files.ts), [Importdialog](https://github.com/ChurchApps/FreeShow/blob/v1.6.8/src/frontend/converters/project.ts)).

## Versionierter Export (Proof of Concept)

`backend/export_history.py` legt die freigegebene Veranstaltung unter einer stabilen Event-ID ab. Das Manifest enthält Datum, Uhrzeit, Standort, aktuelle Revision und alle früheren Versionen samt SHA-256-Prüfsumme. Jede Revision hat eine eigene FreeShow-Projekt-ID. Die Veröffentlichung erfolgt unter einem Dateilock; die Manifestdatei wird nach Fertigstellung der Exportdatei atomar ersetzt. Vorhandene alte Exporte werden nicht entfernt.

Im Forschungsbranch kann die lokale Beta-Export-API mit `FREESHOW_VERSIONED_EXPORTS=1` und `FREESHOW_BETA=1` verwendet werden. Zusätzlich zum bestehenden `/api/save`-Payload muss der Aufrufer `approved: true` und `export_event` mit `id`, `date` (ISO), `time` (HH:MM) und `location` übergeben. Ohne ID wird eine UUID erzeugt, die über die Ergebnisrevision zurückgegeben und beim nächsten Speichern erneut übergeben werden muss. Für Kalendertermine wird später die bestätigte Kalender-ID übergeben. Die Produktionsintegration in die Oberfläche und die explizite Freigabeoberfläche sind noch offen. Der Forschungsmodus erzeugt Dateien unter `services/versioned-beta/` und pusht diese nicht.

Der technische POC exportiert dateibasierte Projekte ohne eigene eingebettete Medien als natives JSON. Er lehnt Medienpakete im API-Sync ab, weil Medienpfade und die Verteilung der Dateien noch nicht zuverlässig umgesetzt sind. Das korrekte native Medien-ZIP wurde separat geprüft. Der Sync liest auch die bisher erzeugten ZIPs mit `project.json` für eine manuelle Notfall-Auswahl und kann sie über die API importieren, sofern keine eingebetteten Medien erforderlich sind.

## FreeShow-API und Wiederholung

Die [API-Aktionen](https://github.com/ChurchApps/FreeShow/blob/v1.6.8/src/frontend/components/actions/api.ts) und [Implementierung](https://github.com/ChurchApps/FreeShow/blob/v1.6.8/src/frontend/components/actions/apiHelper.ts) bestätigen die Verwendung von `set_show` für vollständige Show-Objekte, `create_project` für ein Projekt mit vorgegebener ID, `add_to_project` für geordnete Einträge und `get_show`/`get_project` zur Überprüfung. Der Client erzeugt umgebungsspezifische IDs für Projekte und automatisch generierte Shows. Wiederholte Importe prüfen den bereits vorhandenen Zustand und überspringen identische Projekte; abweichende oder unvollständige vorhandene Projekte werden erhalten und zur Prüfung gemeldet. Fehlende Lied-IDs werden vor einer Änderung erkannt. Die Tests haben festgestellt, dass FreeShow eingebaute Gruppenbezeichnungen lokalisiert; der Vergleich berücksichtigt dies, während Text, Farben und Layout geprüft werden.

Die echte Testinstallation wurde mit dem offiziellen, per SHA-256 geprüften 1.6.8-amd64-Paket, einem virtuellen Bildschirm und separat konfigurierten Daten- und Konfigurationsverzeichnissen ausgeführt. Die Testdaten sind vollständig synthetisch. Geprüft wurden REST-Passwortschutz, fehlende Lieder, vollständiger Show-Import, exakte Eintragsfolge, erneuter Sync ohne Duplikate, Offline-Cache und Fortbestand nach Schließen und Neustart. Der normale Sync startet keine Präsentation und verwendet keine Löschaktionen. `id_select_project` und `add_to_project` ändern die Projektauswahl; der Sync ist deshalb vor Gottesdienstbeginn auszuführen. Bei bekannten zusätzlichen Ausgängen deren IDs in `output_ids` konfigurieren; die API-Prüfung deckt ohne diese Konfiguration nur den ersten aktiven Ausgang ab. Der Sync speichert nicht durch automatisches Schließen von FreeShow, sondern nutzt den regulären FreeShow-Speichervorgang beim Beenden bzw. Autosave. Im Test wurde das Speichern durch reguläres API-Schließen der isolierten Testinstanz verifiziert.

## Lokaler Sync: Einrichtung und Benutzung

Voraussetzungen sind Python 3, Git und FreeShow 1.6.8. Für jedes private Export-Repository wird ein eigener SSH-Deploy-Key mit ausschließlich lesendem Zugriff benötigt. Die öffentliche Hälfte wird auf GitHub hinterlegt, der private Schlüssel bleibt auf dem jeweiligen Rechner. Der Sync benutzt `git fetch` in einem lokalen Bare-Cache und ruft weder Git-Push noch private Repository-Änderungen auf. Der SSH-Host muss bereits vertrauenswürdig eingerichtet sein.

1. `scripts/freeshow-sync.example.json` in beispielsweise `~/.config/freeshow-sync/config.json` kopieren. Die Platzhalter für die privaten Git-Quellen, Schlüsselpfade, den Standort und die Profilnamen lokal eintragen. Das gemeinsame Produktionsmanifest ist bis zur Produktivfreigabe ein vorgesehener Pfad; es existiert noch nicht.
2. In FreeShow unter Einstellungen/Verbindungen den Companion-/API-Zugang mit einem eigenen Passwort aktivieren. Der Client spricht ausschließlich `127.0.0.1`; FreeShow 1.6.8 bindet seinen API-Server standardmäßig auch an andere Netzwerkschnittstellen, daher ist das Passwort zwingend erforderlich und der Netzwerkzugriff entsprechend einzuschränken.
3. Das Passwort für den Testlauf ohne Speicherung in Git eingeben:

```bash
read -rs FREESHOW_API_PASSWORD
export FREESHOW_API_PASSWORD
python3 scripts/freeshow_sync.py --config ~/.config/freeshow-sync/config.json --profile laptop --source beta --list
```

**Festes Profil:** Nach Einrichtung des Standorts einmalig einen Startaufruf konfigurieren, der nach dem Start von FreeShow ausgeführt wird. Er wartet auf die API, lädt die aktuellen veröffentlichten Versionen der konfigurierten Quelle vorab und wählt den nächsten zeitlich passenden Gottesdienst am Standort.

```bash
python3 scripts/freeshow_sync.py --config ~/.config/freeshow-sync/config.json --profile kirchenrechner
```

Für einen späteren unbeaufsichtigten Start kann das API-Passwort über eine lokale, für andere Benutzer nicht lesbare Environment-Datei eines User-Systemd-Dienstes bereitgestellt werden. Eine automatische Installation auf dem Kirchen-PC wurde noch nicht vorgenommen. Der Sync soll vor Beginn der Veranstaltung laufen. Bei gleichzeitigem Dienst am selben Standort meldet er eine Mehrdeutigkeit.

**Mobiles Profil:** Die interaktive Auswahl zeigt Quellen und bestätigte Gottesdienste. Alternativ sind direkte Aufrufe für eine konkrete Umgebung und Event-ID verfügbar. Die Caches für Beta und Produktion sind getrennt.

```bash
python3 scripts/freeshow_sync.py --config ~/.config/freeshow-sync/config.json --profile laptop
python3 scripts/freeshow_sync.py --config ~/.config/freeshow-sync/config.json --profile laptop --source beta --event-id BEISPIEL-ID
python3 scripts/freeshow_sync.py --config ~/.config/freeshow-sync/config.json --profile laptop --source beta --offline --list
```

Bei fehlender Verbindung verwendet der Client das letzte vollständig geladene, geprüfte Manifest. `--cache-only` lädt ohne FreeShow-Änderung vorab herunter. Für eine Notfall-Dateiauswahl im mobilen Profil kann `--manual-file` auf eine bereits vorhandene Projektdatei innerhalb des Caches der explizit gewählten Umgebung zeigen. Dabei werden bestehende Projekt-IDs für die jeweilige Umgebung getrennt.

## Alternativen

| Ansatz | Bewertung |
|---|---|
| REST-API + lesender Git-Sync | Funktionierender POC mit dem vorhandenen FreeShow-Client. Geringe Abhängigkeit von internen FreeShow-Dateien. |
| S3-Cloud-Sync | Seit [1.6.8-beta.8](https://github.com/ChurchApps/FreeShow/releases/tag/v1.6.8-beta.8) verfügbar. Der [S3-Sync-Manager](https://github.com/ChurchApps/FreeShow/blob/v1.6.8/src/electron/cloud/S3SyncManager.ts) liest und schreibt den nativen Cloud-Datenstand. Ein selektiver Gottesdienst-Publisher ist damit nicht direkt gegeben; ein zusätzlicher Adapter und eine Konfliktstrategie wären nötig. |
| Generischer Content Provider | [Issue #3979](https://github.com/ChurchApps/FreeShow/issues/3979) beschreibt weiterhin eine offene Erweiterung für beliebige Planungsplattformen. Sobald eine stabile Spezifikation verfügbar ist, wäre dies ein sinnvoller langfristiger Integrationsweg. |
| Nativer Import-Trigger | Das bestehende Import-IPC verarbeitet die beiden korrekten Formate. Ein authentifizierter nativer API-Importbefehl wäre ein kleiner Upstream-Ausbau, insbesondere für Medienpakete. Der vorhandene Downloads-Watcher erfordert eine Bestätigung und eignet sich daher nicht für vollständig unbeaufsichtigte Abläufe. |

## Reproduzierbare Tests

```bash
python3 -m unittest discover -s tests -p test_export_sync.py -v
```

Für den echten FreeShow-Test das offizielle 1.6.8-amd64-Paket außerhalb des Repositorys entpacken und Playwright sowie Xvfb lokal für die Testausführung zur Verfügung stellen. Der Test erzeugt alle Daten in einem neuen temporären Verzeichnis.

```bash
FREESHOW_TEST_BINARY=/tmp/freeshow-test/opt/FreeShow/freeshow \
FREESHOW_TEST_XVFB=/usr/bin/Xvfb \
NODE_PATH=/pfad/zu/node_modules \
node tests/test_sync_real_freeshow.cjs
```

**Produktivstatus:** Dieser Forschungsbranch dient der technischen Prüfung. Die neue Exportlogik wurde nicht auf einen VPS deployed. Ein echter Import des alten `.project`-ZIP-Formats des Planers in FreeShow 1.6.8 ist nachweislich fehlgeschlagen und muss vor einer produktiven Baukastenfreigabe berücksichtigt werden.
