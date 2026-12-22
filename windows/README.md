# FreeShow Sync für Windows x64 – Beta-Test

## Benutzung

1. Das vollständige ZIP in einen beliebigen Ordner entpacken und **FreeShow-Sync.exe** doppelklicken. Python, Git und SSH sind im Paket enthalten. Es wird keine Installation mit Administratorrechten benötigt. Die EXE ist ein unsignierter Testbuild; sie benötigt die mitgelieferten Ordner.
2. **Beta einrichten** öffnen und das ausschließlich dafür angelegte private Beta-Export-Repository als `Besitzer/Repository` eintragen. Den lokalen Leseschlüssel erstellen und seinen öffentlichen Teil in GitHub unter Settings → Deploy keys hinzufügen. „Allow write access“ ausgeschaltet lassen. Zugangsdaten werden weder im Paket noch in Git gespeichert.
3. **Standorte laden** drücken, die gewünschten Standorte anklicken und synchronisieren. Kommende Gottesdienste inklusive heute stehen aufsteigend in der Liste, im Archiv werden vergangene Termine absteigend angezeigt. Die Offline-Daten bleiben erhalten.
4. FreeShow mit dem Startknopf öffnen. Bei Bedarf einmal den richtigen Installationspfad auswählen. Der Companion-Basisport ist 5505, der lokale REST-Port 5506. Das FreeShow-API-Passwort in der App eingeben, einen Termin wählen und **In FreeShow öffnen** anklicken. Die App startet keine Präsentation und verwendet die vorhandenen Schutzprüfungen des gemeinsamen API-Kerns.
5. Für die Remote auf dem Handy in FreeShow die passwortgeschützte Remote aktivieren, die tatsächliche LAN-Schnittstelle und den Remote-Port (Standard 5510) in Sync auswählen und den QR-Code scannen. Der QR-Code enthält nur die lokale Adresse. Kein Passwort wird darin gespeichert.

Die Einstellungen, der eigene private Leseschlüssel und der Offline-Cache liegen unter `%LOCALAPPDATA%\FreeShow-Sync-Beta`. Beim Wechsel des Repositorys bleiben die getrennten Caches und Schlüssel bestehen. Beta ist die einzige angebotene Datenquelle; es sind keine Testgottesdienste im Paket enthalten. Eine neue Geräte-Kopplung am Planer ist in dieser Version nicht enthalten.

## Build auf Linux amd64

Der Build benutzt fest gepinnte Downloads mit SHA-256-Prüfung: CPython 3.13.18 von [python-build-standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215), [MinGit 2.56.1.2](https://github.com/git-for-windows/git/releases/tag/v2.56.1.windows.2), SSH-Keygen aus demselben PortableGit-Release, [Zig 0.15.2](https://ziglang.org/download/) und die Python-Module `qrcode` und `colorama`. Die originalen Runtime-Lizenzen sind im Paket enthalten. Zum Bauen Python 3.13, 7-Zip, Netzwerkzugang und ungefähr 2 GB temporären Speicher verwenden.

```sh
python3 windows/build_portable.py --downloads /tmp/freeshow-windows-downloads
```

Das ZIP entsteht unter `dist/FreeShow-Sync-Windows-x64-0.2.1.zip`. Der Build kompiliert einen echten Windows-x64-Launcher mit `asInvoker`-Manifest und legt den portablen Windows-Python-/Git-Runtime daneben. Keine GitHub-Rechte, keine Schlüssel und keine privaten Repository-Inhalte werden für den Build benötigt.

Die Windows-App verwendet den gemeinsamen Sync-Kern; die Windows-spezifische Oberfläche, Prozess-, ACL- und Netzwerkfunktionen bleiben separat. Die Linux-Anwendung wird weiterhin auf ihrem eigenen geprüften Branch gepflegt.

## Abnahme dieser Testversion

Die erzeugte `.exe` wurde als PE32+ für Windows x64, Windows-GUI-Subsystem und `asInvoker`-Manifest geprüft. Die gepackten App-Quelldateien entsprechen dem Feature-Branch. Tkinter, QR-Bibliothek, MinGit, SSH und SSH-Keygen sind im ZIP enthalten. Der gemeinsame Export-/Sync-Kern wurde mit lokalem synthetischem Git-Repository geprüft. Die Tk-Oberfläche wurde unter Linux in einer eigenen Xvfb-Anzeige mit gemockten Windows-Systemfunktionen getestet (`windows/test_ui.py`): kommende/Archiv-Ansicht, Standortauswahl, explizite Projektwahl, Startschutz und QR-Adresse.

Ein tatsächliches Windows-System war nicht verfügbar. Der zusätzliche Versuch mit einer ausschließlich temporär entpackten Wine-Kompatibilitätsumgebung scheiterte beim Initialisieren der Windows-System-DLLs. Die echte Ausführung unter Windows, insbesondere Windows-ACL, GitHub-SSH, native FreeShow-Erkennung und der FreeShow-API-Import, müssen daher auf dem Windows-Testgerät geprüft werden. Der Build ist unsigniert und enthält keine privaten Daten oder GitHub-Berechtigungen.
