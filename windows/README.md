# FreeShow Sync für Windows x64 – Produktion und Beta

## Benutzung

1. Das vollständige ZIP in einen beliebigen Ordner entpacken und **FreeShow-Sync.exe** doppelklicken. Python, Git und SSH sind im Paket enthalten. Es wird keine Installation mit Administratorrechten benötigt. Die EXE ist ein unsignierter Testbuild; sie benötigt die mitgelieferten Ordner.
2. **Quelle einrichten** öffnen und das ausschließlich dafür angelegte private Export-Repository der ausgewählten Quelle als `Besitzer/Repository` eintragen. Den lokalen Leseschlüssel erstellen und seinen öffentlichen Teil in GitHub unter Settings → Deploy keys hinzufügen. „Allow write access“ ausgeschaltet lassen. Zugangsdaten werden weder im Paket noch in Git gespeichert.
3. **Standorte laden** drücken, die gewünschten Standorte anklicken und synchronisieren. Kommende Gottesdienste inklusive heute stehen aufsteigend in der Liste, im Archiv werden vergangene Termine absteigend angezeigt. Die Offline-Daten bleiben erhalten.
4. FreeShow mit dem Startknopf öffnen. Bei Bedarf einmal den richtigen Installationspfad auswählen. Der Companion-Basisport ist 5505, der lokale REST-Port 5506. Das FreeShow-API-Passwort in der App eingeben, einen Termin wählen und **In FreeShow öffnen** anklicken. Die App startet keine Präsentation und verwendet die vorhandenen Schutzprüfungen des gemeinsamen API-Kerns.
5. Für die Remote auf dem Handy in FreeShow die passwortgeschützte Remote aktivieren, die tatsächliche LAN-Schnittstelle und den Remote-Port (Standard 5510) in Sync auswählen und den QR-Code scannen. Der QR-Code enthält nur die lokale Adresse. Kein Passwort wird darin gespeichert.

Die Einstellungen, der eigene private Leseschlüssel und der Offline-Cache liegen unter `%LOCALAPPDATA%\FreeShow-Sync-Beta`. Beim Wechsel des Repositorys bleiben die getrennten Caches und Schlüssel bestehen. Produktion und Beta haben jeweils eigene Schlüssel, Standorte und Caches; es sind keine Testgottesdienste im Paket enthalten. Eine neue Geräte-Kopplung am Planer ist in dieser Version nicht enthalten.

## Build auf Linux amd64

Der Build benutzt fest gepinnte Downloads mit SHA-256-Prüfung: offizielle symbolreduzierte CPython-3.13.18-Runtime von [python-build-standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215), [MinGit 2.56.1.2](https://github.com/git-for-windows/git/releases/tag/v2.56.1.windows.2), SSH-Keygen aus demselben PortableGit-Release, [Zig 0.15.2](https://ziglang.org/download/) und die Python-Module `qrcode` und `colorama`. Die originalen Runtime-Lizenzen sind im Paket enthalten. Debugsymbole wurden durch die offizielle stripped-Runtime vermieden. Pip, ensurepip und venv werden für die fest gebündelte App nicht benötigt und sind im neuen Paket weggelassen; MinGit einschließlich SSH bleibt vollständig erhalten. Zum Bauen Python 3.13, 7-Zip, Netzwerkzugang und ungefähr 2 GB temporären Speicher verwenden.

```sh
python3 windows/build_portable.py --downloads /tmp/freeshow-windows-downloads
```

Das ZIP entsteht unter `dist/FreeShow-Sync-Windows-x64-0.2.4.zip`. Der Build kompiliert einen echten Windows-x64-Launcher mit `asInvoker`-Manifest und legt den portablen Windows-Python-/Git-Runtime daneben. Keine GitHub-Rechte, keine Schlüssel und keine privaten Repository-Inhalte werden für den Build benötigt.

Die Windows-App verwendet den gemeinsamen Sync-Kern; die Windows-spezifische Oberfläche, Prozess-, ACL- und Netzwerkfunktionen bleiben separat. Die Linux-Anwendung wird weiterhin auf ihrem eigenen geprüften Branch gepflegt.

## Abnahme dieser Testversion

Die erzeugte `.exe` wurde als PE32+ für Windows x64, Windows-GUI-Subsystem und `asInvoker`-Manifest geprüft. Die gepackten App-Quelldateien entsprechen dem Feature-Branch. Tkinter, QR-Bibliothek, MinGit, SSH und SSH-Keygen sind im ZIP enthalten. Der gemeinsame Export-/Sync-Kern wurde mit lokalem synthetischem Git-Repository geprüft. Die Tk-Oberfläche wurde unter Linux in einer eigenen Xvfb-Anzeige mit gemockten Windows-Systemfunktionen getestet (`windows/test_ui.py`): kommende/Archiv-Ansicht, Standortauswahl, explizite Projektwahl, Startschutz und QR-Adresse.

JP hat für v0.2.1 den nativen Windows-Start, den QR-Code und die Synchronisation aus GitHub zurückgemeldet. Bei einer tatsächlich aktiven Folie greift der beabsichtigte Live-Schutz. Ein eigenes tatsächliches Windows-Testsystem für v0.2.4 war nicht verfügbar. Der zusätzliche Versuch mit einer ausschließlich temporär entpackten Wine-Kompatibilitätsumgebung scheiterte beim Initialisieren der Windows-System-DLLs. Die echte Ausführung unter Windows, insbesondere die aktualisierte ACL-Prüfung, GitHub-SSH-Abruf, native FreeShow-Erkennung und der FreeShow-API-Import nach einem manuellen Clear, müssen daher mit v0.2.4 auf dem Windows-Testgerät bestätigt werden. Der Build ist unsigniert und enthält keine privaten Daten oder GitHub-Berechtigungen.

## Kurze native Windows-Abnahme für v0.2.4

- ZIP vollständig entpacken, EXE starten, vorhandener Beta-Repositoryname und Leseschlüssel bleiben erhalten. Bei erstmaliger Einrichtung eigenen Leseschlüssel registrieren. Die App muss die Standorte ohne zusätzliche Git-Befehle laden.
- Einen freigegebenen Gottesdienst synchronisieren, Standortwahl und kommende/Archiv-Ansicht prüfen. Offline-Modus einschalten; der gespeicherte Termin bleibt verfügbar.
- FreeShow starten, eine Show als Vorschau auswählen, den gespeicherten Testgottesdienst explizit öffnen. Wiederholen; die Projektliste soll keine Duplikate enthalten.
- Eine Folie aktiv präsentieren und danach erneut öffnen versuchen. Die App muss blockieren und zum manuellen Clear/Stopp auffordern. In FreeShow selbst leeren, erneut öffnen; dann muss der Import in derselben FreeShow-Sitzung möglich sein. Die App leert keine Ausgabe automatisch.
- QR-Code im gleichen LAN mit passwortgeschützter Remote öffnen und beim Schließen der Sync-App prüfen, dass FreeShow weiterläuft.
