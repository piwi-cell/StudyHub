# Automatische ZIP auf dem Release-Mac

Der Agent prüft alle zehn Minuten den aktuellen main-Stand. Bei ausgeschaltetem Mac oder mehreren schnellen Merges zählt nur der neueste Stand. Direkte Pushes, fehlgeschlagene oder laufende Tests sowie ältere Stände werden übersprungen bzw. blockiert. Der lokale Stand 7fca1cf muss mit seiner Git-Historie in main enthalten sein. Bei Squash erst den vollständigen Funktionsumfang prüfen und BASE bewusst neu setzen.

## Einmalig einrichten

1. Im eigenen Google-Cloud-Projekt Drive API und Google Picker API aktivieren, OAuth-Desktopclient und einen auf Picker beschränkten API-Key erstellen. Desktop-JSON außerhalb des Repos aufbewahren. Im externen OAuth-Testbetrieb können Refresh-Tokens nach sieben Tagen ablaufen.
2. Im Checkout mit eingerichteter Projektumgebung durch `.venv/bin/python tools/connect_release.py /Pfad/zum/Desktop-Client.json` anmelden. Nur die bestehende StudyHub-Startpaket.zip wählen. Keine Schlüssel in Git oder Chat. Der Mac-Schlüsselbund speichert die Zugangsdaten.
3. Mit angemeldeter GitHub CLI und nach Freigabe des Quellstands `/usr/bin/python3 tools/install_release.py` ausführen. Beim Schlüsselbundzugriff auf Rückfragen achten. Der LaunchAgent läuft als angemeldeter Benutzer und baut Code aus main. Nur vertrauenswürdige Änderungen mergen.
4. Unter ~/Library/Application Support/StudyHubRelease liegen release.log, error.log, stand und vorher.zip. Beim ersten Upload die heruntergeladene ZIP und den Zugriff des eingeladenen Kontos prüfen.

## Stoppen und Wiederherstellen

Mit `launchctl bootout gui/$(id -u)/de.studyhub.release` anhalten. Die Datei ~/Library/LaunchAgents/de.studyhub.release.plist vor Neuinstallation archivieren. Bei unklarem Upload bleibt offen als Sperre liegen. Version, Prüfsumme und Freigaben in Drive prüfen. Bei Bedarf vorher.zip als neue Version derselben Datei hochladen. Erst nach Klärung offen archivieren und den Agenten wieder starten. Bei geänderten Berechtigungen diese separat prüfen. Der Agent ändert keine Freigaben.

https://developers.google.com/workspace/drive/api/reference/rest/v3/files/update
https://developers.google.com/workspace/drive/picker/guides/overview
