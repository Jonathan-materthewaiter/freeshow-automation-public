# Windows Sync v0.2.2 – Release-Kandidat

## Paketgröße

| Bestandteil, komprimiert | v0.2.1 | v0.2.2 (gerundet) |
|---|---:|---:|
| MinGit und SSH | 52,5 MiB | 52,5 MiB |
| Python-Runtime samt Tk/QR | 45,7 MiB | 15,9 MiB |
| ZIP inklusive App und Metadaten | 99,0 MiB | 69,0 MiB |

Die vorherige Python-Runtime enthielt rund 23,6 MiB komprimierte PDB-Debugsymbole. Der Build nutzt jetzt das offiziell bereitgestellte `install_only_stripped`-Archiv derselben Python-Version und entfernt ausschließlich die nicht benötigten Python-Installationswerkzeuge pip, ensurepip und venv. Python, Tcl/Tk, QR-Bibliothek, alle Runtime-DLLs, Git, SSH und SSH-Keygen sowie ihre Lizenzen bleiben enthalten. Keine ausführbare Datei wird gepackt oder nachträglich modifiziert. Der große verbleibende Anteil kommt von der vollständigen MinGit-Runtime; damit ist die portable App unabhängig von einer separat installierten Git-Version. Eine kleinere Variante ohne MinGit würde ein vorinstalliertes, geeignetes Git-for-Windows einschließlich SSH und SSH-Keygen voraussetzen und bräuchte eine eigene Abnahme.

Windows-ZIP SHA-256: `b25e533e9047b4a38ce6b9e123c51de860a3d128fe76d5a3b7c1681c0334595b`. Linux `.deb` SHA-256: `8dd90d7f82e1654b4f08800ee99d00a4f16fd97b09095104e1048e42f6666543`. Bei der Prüfung waren sämtliche Git-Dateien nach CRC und Dateigröße mit v0.2.1 identisch. Das Windows-Paket hat ungefähr 30 Prozent weniger ZIP-Größe.

## Sicherheit und Funktion

- Getrennte, repositorybezogene Leseschlüssel und GitHub-Host-Pin bleiben erhalten. Die Windows-ACL wird nach der Einschränkung zusätzlich auf Eigentümer und unzulässige weitere Berechtigungen geprüft. Ein fehlender öffentlicher Schlüssel wird aus dem bestehenden privaten Schlüssel wiederhergestellt; ein nicht passendes Schlüsselpaar wird abgelehnt.
- Git verwendet für die konfigurierte SSH-Quelle auch beim initialen Bare-Cache eine isolierte Konfiguration und beschränkt den Transport auf SSH. Der Client führt keinen Push aus.
- Die FreeShow-Prüfung verlangt weiterhin alle Clear-Statusfelder. Nur das tatsächlich leere Ausgabeobjekt nach manuellem Clear wird als leer behandelt. Eine aktive Folie, Audio und Timer werden weiterhin blockiert. Die Meldung erklärt den manuellen Clear-/Stopp-Schritt.

## Tests

- Gezielter UI-Test mit gemockten Windows-Systemfunktionen auf Linux/Xvfb: schmales und breites Fenster, fest sichtbarer Öffnen-Button, kommende/Archiv-Ansicht, Standortauswahl, QR und Startschutz.
- Reproduktion in echter isolierter FreeShow-1.6.8-Instanz: Vorschau, aktive Testfolie, manuelles Clear, erneuter Import in derselben Sitzung, stummes Testaudio und aktiver Timer. Die Live-Fälle wurden vor jeder Projektmutation blockiert; der geleerte Zustand ließ den Import zu. Ein anschließender enger Regressionstest hält die Rohdatenprüfung konservativ.
- Lokale synthetische Export-/Git-Tests, Schlüssel-Wiederherstellung und Prüfung der Windows-ACL-Befehlsargumente. Keine private GitHub-Quelle wurde für diese Entwicklung abgerufen.

Native Rückmeldung zu v0.2.1: Windows-App und QR funktionieren, die Sperre bei einer tatsächlich laufenden Folie war korrekt. Der vollständige native Windows-Ende-zu-Ende-Test der v0.2.2 bleibt erforderlich; siehe Windows-Abnahme in [README.md](README.md). Die Pakete sind Test-Releases und wurden lokal gebaut. Main oder VPS wurden für diesen Release-Kandidaten nicht verändert.
