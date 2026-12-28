# StudyHub · Einstieg für Mitwirkende

StudyHub bündelt Uni-Unterlagen und Prüfungsvorbereitung auf dem Mac. Viele Funktionen aktivierst du erst unter **Einstellungen › Bausteine**.

## Vision

StudyHub soll Studierende von einer offenen Frage bis zur selbstständig gelösten Aufgabe begleiten. Ein Beispiel aus Analysis zeigt, wie die Funktionen zusammenspielen.

> Beim Ableiten vergesse ich die innere Ableitung. Im Reader lasse ich mich zur Kettenregel abfragen. Die Fehlerliste hält fest, was ich übersehen habe. Ich erstelle eine Karte zur Regel und prüfe später an einer Originalaufgabe, ob ich sie anwenden kann.

Für uns als Team heißt das, dass jede Lernfunktion einen verständlichen nächsten Schritt anbieten sollte. StudyHub hält Quellen, Ergebnisse und Fortschritt im Kurs zusammen. Wer möchte, überlässt Claude die aufwendige Analyse und prüft das Ergebnis in der App. Die wichtigsten Lernwege sollen auch ohne KI benutzbar bleiben.

## Was die App kann

**Kurse** – ILIAS synchronisieren, neue Dateien filtern, eigene Unterlagen einsortieren, PDFs durchsuchen und ecoreps einbinden.

### Lernen

- **Reader** – PDF und Lernwerkzeuge stehen nebeneinander. Im Tab „Fragen“ antwortet Claude zur aufgeschlagenen Seite, auch bei Formeln, Grafiken und Scans. „Teste mich“ erzeugt mit KI Fragen zu einer konkreten Seite. „Passende Übung“ sucht eine Aufgabe im vorhandenen Material.
- **Fehlerliste** – Falsche und teilweise richtige Antworten lassen sich mit der zugehörigen Seite wiederfinden. So kannst du die Erklärung gezielt nachlesen.
- **Karteikarten** – Eigene Karten schreiben, Anki- oder Textdateien importieren und Karten aus Kursmaterial erstellen lassen. Die eigene Bewertung bestimmt, wann die Karte wieder fällig wird.
- **Lernseiten** – Eine Formelsammlung, ein Glossar oder ein Übungsblatt als eigenen Kurstab anlegen lassen. Aufgaben mit „gekonnt“ oder „nochmal“ markieren. Offene Aufgaben erscheinen unter „Heute dran“.
- **Lernthemen und Zusammenfassungen** – Kernaussagen, wichtige Begriffe und prüfungsrelevante Inhalte einer Datei aufbereiten und später wieder aufrufen.
- **Artefakte und Links** – Externe Lernhilfen direkt im Kurs verlinken. Ein Link überträgt keine Übungsergebnisse zurück in die App.
- **Heute lernen** – Auf der Startseite eine kurze Einheit mit neuen oder fälligen Originalaufgaben starten. Die Auswahl erscheint nur bei geeignetem Aufgabenmaterial und aktiviertem Reader.

### Klausuren

- **Altklausuren** – Eine importierte Prüfung nach Jahr auswählen. PDF-Ausschnitte erhalten Formeln, Abbildungen und Antwortoptionen im Original. Offizielle Lösungen müssen beim Import hinterlegt werden.
- **Klausurlayout** – Dauer, Gesamtpunkte und Aufgabentypen je Kurs aus belegten Quellen festlegen. Fehlen Angaben, erst nachfragen. Änderungen gelten beim nächsten Start.
- **Probeklausuren** – Mit Aufgaben aus dem Pool oder einem vorbereiteten Entwurf üben. Ein mögliches Layout für Analysis umfasst 25 Multiple-Choice-Aufgaben, 45 Punkte und 60 Minuten. Andere Kurse können ganz anders aufgebaut sein.
- **Sofortfeedback** – Eine Antwort einzeln abgeben und direkt prüfen. Der hinterlegte Lösungsweg hilft, den Fehler nachzuvollziehen.
- **Prüfungsmodus** – Unter Zeitdruck arbeiten, Antworten zwischenspeichern und erst nach Abgabe die Auswertung sehen.
- **Wiederholung** – Frühere Ergebnisse im Verlauf ansehen und mit „Meine Fehler üben“ gezielt falsch beantwortete Aufgaben wiederholen.
- **Klausur-Radar** – Nachsehen, in welchen archivierten Klausuren ein Thema vorkam. „Wo wurde das erklärt?“ sucht passende Fundstellen in den lokal verfügbaren Texten. Häufigkeiten sind keine Prognose.
- **Geraten und Fehlerarten** – Auch einen richtigen Zufallstreffer zum Wiederholen markieren. Fehlerarten korrigieren und eine passende Originalaufgabe aus einem anderen Jahr suchen.
- **Mit Claude besprechen** – Eine Gesprächsvorlage vor dem Teilen prüfen. Im Prüfungsmodus steht sie erst nach Abgabe bereit.

### Claude und externe KI-Dienste

- **In der App** – Unter Einstellungen › KI den Anbieter einrichten und prüfen. Im Chat Fragen zum geöffneten Dokument oder zum Kurs stellen.
- **In Claude Desktop** – „Claude Desktop verbinden“ separat einrichten. Über die lokale Schnittstelle MCP kann Claude mit Freigabe Kurse auflisten, Folien und Aufgaben lesen und die Fehlerliste auswerten. [Einrichtung und Werkzeuge](mcp.md)
- **Ergebnisse zurückgeben** – Claude kann Karten, Lernseiten, Klausurlayouts und Entwürfe in StudyHub speichern. Ein gespeicherter Entwurf startet keinen Timer.
- **Neuer Chat** – Mit `read_course_context` kann Claude Kursmaterial, Klausurthemen und bisherige Bewertungen einordnen. Eine Lerneinheit verweist auf konkrete Versionen von Originalaufgaben. Geänderte Aufgaben müssen neu ausgewählt werden.
- **Ausprobieren** – „Lies meine Fehler in Analysis. Zeige mir zwei passende Skriptstellen mit Seitenzahl und schlage drei Lernkarten vor. Speichere erst nach meiner Bestätigung.“
- **Datenschutz** – Die Verbindung zu StudyHub läuft lokal. Abgerufene Inhalte können an den KI-Anbieter übertragen werden. Nur freigegebene Materialien verwenden und Schreibzugriffe prüfen.

**Weitere Bausteine** – Auslastung der Mannheimer Bibliotheken, Verlauf und Benachrichtigungen.

## Einrichten

Mit deinem eingeladenen GitHub-Konto auf dem Mac anmelden. Im Terminal ausführen

```sh
git clone https://github.com/piwi-cell/StudyHub.git
cd StudyHub
bash scripts/setup.sh
./"ILIAS-Sync starten.command" --demo
```

Die Demo braucht keine echten Kursdaten. Für eigene Kurse in der regulären App ILIAS anmelden und einen Zielordner wählen. Vom 23.12.2026 bis einschließlich 10.01.2027 brauchst du außerhalb des Campusnetzes das [Uni-VPN](https://www.uni-mannheim.de/it/services-anleitungen/vpn/).

## Änderungen beitragen

1. Lies `AGENTS.md` und `CLAUDE.md`. Wähle eine Aufgabe aus `ISSUES.md`. Starte mit sauberem Arbeitsverzeichnis. Pro Aufgabe ein Branch, z. B. `ui/kurssuche`.
2. Arbeite in `core/` für Sync, `server/` für API und Bausteine oder `ui/studyhub/` für die Oberfläche. Nur künstliche Testdaten verwenden. Keine Zugangsdaten, echten PDFs oder lokalen Einstellungen committen.
3. Beispielablauf mit Git und der Projektumgebung auf dem Mac

```sh
git switch main
git pull --ff-only
git switch -c ui/kurssuche
# Jetzt ändern und Tests ergänzen
.tools/uv run ruff check .
.tools/uv run pytest -q
./"ILIAS-Sync starten.command" --demo
git status --short
git add -p
git diff --cached
git commit -m "Hxx: Kurssuche um Dateifilter ergänzen"
git push -u origin HEAD
```

Ersetze Hxx durch die Issue-Nummer. Neue Dateien einzeln mit `git add <Pfad>` aufnehmen. Nur bei grünen Tests pushen. Öffne einen Pull Request gegen main, fülle die Vorlage aus und dokumentiere den Mac-Test. Merge nach Freigabe. Keine direkten Pushes auf main.
