# Fehlerbilder

Katalog wiederkehrender Probleme: Symptom, Ursache, Prüfung, Lösung. `studyhub_diagnose` (MCP) liest diese
Datei und vergleicht die Zeile **Erkennung** (regulärer Ausdruck, Python-Syntax, ohne Groß-/Kleinschreibung)
mit den letzten Zeilen von `ILIAS-Sync.log` und `ILIAS-Sync-pferd.log`. Einträge ohne Erkennung gelten nur
als Nachschlagewerk.

Format je Eintrag: Überschrift `### F<nr> · Titel`, darunter die Zeilen `- **Symptom:**`, `- **Erkennung:**`
(optional, Ausdruck in Backticks), `- **Bereich:**` (optional; `Abgleich` = gilt als erledigt, wenn danach ein
Abgleich gelungen ist), `- **Ursache:**`, `- **Prüfung:**`, `- **Lösung:**`. Neue Fehlerbilder
bekommen die nächste freie Nummer; Nummern werden nie neu vergeben.

### F01 · ILIAS-Anmeldung abgelehnt
- **Symptom:** Mitteilung „ILIAS-Anmeldung fehlgeschlagen“, keine neuen Dateien.
- **Erkennung:** `Anmeldung abgelehnt|Uni-ID oder Passwort falsch`
- **Bereich:** Abgleich
- **Ursache:** Uni-Passwort geändert oder falsch gespeichert.
- **Prüfung:** `studyhub_status` → `passwort_gespeichert`; Protokoll `ILIAS-Sync-pferd.log`.
- **Lösung:** In StudyHub unter Einstellungen › ILIAS-Zugang neu anmelden.

### F02 · Kein Passwort im Schlüsselbund
- **Symptom:** Abgleich bricht sofort ab.
- **Erkennung:** `Kein Passwort im Schlüsselbund`
- **Bereich:** Abgleich
- **Ursache:** Eintrag im Schlüsselbund fehlt (neu eingerichtet, gelöscht, Uni-ID gewechselt).
- **Prüfung:** `studyhub_status` → `passwort_gespeichert`.
- **Lösung:** Einstellungen › ILIAS-Zugang neu anmelden.

### F03 · Zweiter Faktor verlangt
- **Symptom:** Abgleich scheitert trotz richtigem Passwort.
- **Erkennung:** `zweiten Faktor`
- **Bereich:** Abgleich
- **Ursache:** Das ILIAS-Konto verlangt eine Zwei-Faktor-Anmeldung; PFERD unterstützt das hier nicht.
- **Prüfung:** Im Browser bei ILIAS anmelden und schauen, ob ein zweiter Faktor kommt.
- **Lösung:** Derzeit keine automatische; Problem an den Maintainer melden.

### F04 · ILIAS nicht erreichbar
- **Symptom:** „ILIAS nicht erreichbar“ nach etwa einer Stunde Fehlversuchen.
- **Erkennung:** `keine Verbindung zu ILIAS|ClientConnector`
- **Bereich:** Abgleich
- **Ursache:** Kein Internet, VPN/Proxy, ILIAS-Wartung.
- **Prüfung:** `studyhub_status` → `abgleich_fehlversuche`; ilias.uni-mannheim.de im Browser öffnen.
- **Lösung:** Netz prüfen, später erneut synchronisieren. Bei Wartung abwarten.

### F05 · Kursübersicht nicht gelesen
- **Symptom:** Abgleich endet ohne neue Dateien, Meldung „Kursübersicht nicht gelesen“.
- **Erkennung:** `Kursübersicht nicht gelesen`
- **Bereich:** Abgleich
- **Ursache:** ILIAS hat die Seite geändert oder PFERD ist abgestürzt.
- **Prüfung:** `ILIAS-Sync-pferd.log` vollständig lesen (Traceback).
- **Lösung:** Erneut versuchen; bleibt es, mit Ausschnitt aus dem PFERD-Protokoll an den Maintainer melden.

### F06 · Abgleich nach 45 Minuten abgebrochen
- **Symptom:** Abgleich hängt lange und bricht ab.
- **Erkennung:** `Abbruch nach 45 Minuten`
- **Bereich:** Abgleich
- **Ursache:** Sehr große Kurse (Videos) oder langsame Verbindung.
- **Prüfung:** Welche Kurse aktiv sind (`list_courses`), Größe neuer Dateien.
- **Lösung:** Kurse mit großen Videos in Einstellungen › Kurse abwählen oder später erneut starten.

### F07 · Noch nicht eingerichtet
- **Symptom:** Abgleich macht nichts.
- **Erkennung:** `Noch nicht eingerichtet`
- **Bereich:** Abgleich
- **Ursache:** Uni-ID oder Zielordner fehlen in den Einstellungen.
- **Prüfung:** `studyhub_status` → `eingerichtet`, `zielordner`.
- **Lösung:** StudyHub öffnen und die Einrichtung abschließen.

### F08 · Abgleich läuft bereits
- **Symptom:** „Ein Abgleich läuft bereits“, obwohl nichts passiert.
- **Erkennung:** `Ein Abgleich läuft bereits`
- **Bereich:** Abgleich
- **Ursache:** Hintergrund-Job und App starten gleichzeitig; selten ein hängender PFERD-Prozess.
- **Prüfung:** Aktivitätsanzeige nach `pferd_runner` suchen.
- **Lösung:** Einige Minuten warten. Hängt ein Prozess über 45 Minuten, beenden und erneut synchronisieren.

### F09 · Unerwarteter Fehler im Abgleich
- **Symptom:** Mitteilung „StudyHub: unerwarteter Fehler“.
- **Erkennung:** `Unerwarteter Fehler`
- **Bereich:** Abgleich
- **Ursache:** Programmfehler; der Traceback steht im Protokoll.
  Bekannt (behoben 12/2026): Traceback in `run_pferd`, weil der Hintergrund-Job das alte `ILIAS-Sync/venv` suchte, das bei der App-Installation fehlt.
- **Prüfung:** Die Zeilen nach „Unerwarteter Fehler“ in `ILIAS-Sync.log` lesen.
- **Lösung:** Ursache aus dem Traceback beheben (siehe KI-Einweisung, Abschnitt Code) oder melden.

### F10 · Datei nicht in den Zielordner kopiert
- **Symptom:** Datei ist in StudyHub, aber nicht im Finder.
- **Erkennung:** `Zielordner: .* nicht kopiert`
- **Bereich:** Abgleich
- **Ursache:** Zielordner nicht erreichbar (iCloud nicht synchronisiert, externes Laufwerk fehlt) oder Rechte.
- **Prüfung:** `studyhub_diagnose` → Prüfung „Zielordner“; Ordner im Finder öffnen.
- **Lösung:** Laufwerk bzw. iCloud Drive verfügbar machen, erneut synchronisieren. Gelöschte Dateien kopiert
  StudyHub absichtlich nicht erneut.

### F11 · GoodNotes-Import fehlgeschlagen
- **Symptom:** Mitteilung „GoodNotes-Import fehlgeschlagen“.
- **Erkennung:** `GoodNotes: (?!\d+ Dateien)`
- **Ursache:** GoodNotes für Mac fehlt oder ist nicht angemeldet.
- **Prüfung:** GoodNotes öffnen; Einstellungen › GoodNotes in StudyHub.
- **Lösung:** GoodNotes installieren/öffnen oder die Weitergabe abschalten.

### F12 · Notion-Liste wird nicht aktualisiert
- **Symptom:** Keine neuen Einträge in Notion.
- **Erkennung:** `Notion: (?!\d+ Einträge)`
- **Ursache:** Token abgelaufen oder Datenbank nicht mehr freigegeben.
- **Prüfung:** Notion-Integration in Notion prüfen.
- **Lösung:** In StudyHub Notion neu verbinden.

### F13 · Telegram-Bot reagiert nicht oder doppelt
- **Symptom:** Befehle an den Bot bleiben ohne Antwort.
- **Erkennung:** `Telegram-Bot: .*(409|woanders abgefragt)`
- **Ursache:** Ein zweites Programm (zweite StudyHub-Installation, altes Skript) fragt denselben Bot ab.
- **Prüfung:** Laufen zwei StudyHub-Apps oder ein anderes Bot-Programm?
- **Lösung:** Jedem Programm einen eigenen Bot geben bzw. das andere beenden.

### F14 · Schlüsselbund nicht lesbar
- **Symptom:** Telegram oder Abgleich arbeitet nach einem Update nicht; macOS fragt nach dem Schlüsselbund-Passwort.
- **Erkennung:** `Schlüsselbund nicht lesbar`
- **Ursache:** Neues Programm greift zum ersten Mal auf gespeicherte Zugangsdaten zu; Dialog abgelehnt.
- **Prüfung:** Ob ein Schlüsselbund-Dialog offen oder abgelehnt wurde.
- **Lösung:** App neu starten und im Dialog „Immer erlauben“ wählen.

### F15 · Markdown-Fassung fehlt (gescannte PDF)
- **Symptom:** `read_file` liefert kaum Text, Hinweis „gescannte Folien“.
- **Ursache:** Die PDF enthält die Inhalte nur als Bild.
- **Prüfung:** `studyhub_status` → `markdown.gescannt`.
- **Lösung:** Seiten mit `view_pages` ansehen. Erzeugt StudyHub ein Ergebnis für die Datei mit Claude über das Abo,
  überträgt Claude die Seiten dabei einmal in Markdown (verbraucht Abo-Kontingent).

### F16 · Markdown übersprungen
- **Symptom:** Für eine Datei gibt es keine Textfassung.
- **Erkennung:** `Markdown: .* übersprungen`
- **Ursache:** Datei beschädigt, verschlüsselt oder Dateityp nicht unterstützt.
- **Prüfung:** Datei im Finder öffnen.
- **Lösung:** Unverschlüsselte Fassung besorgen; unterstützt sind PDF, PowerPoint, Word, Text, Markdown.

### F17 · MCP-Server „studyhub“ fehlt in Claude Desktop
- **Symptom:** Claude kennt die StudyHub-Werkzeuge nicht.
- **Ursache:** Eintrag in `claude_desktop_config.json` fehlt oder Pfad falsch; Claude Desktop nicht neu gestartet.
- **Prüfung:** Claude Desktop › Einstellungen › Entwickler; Pfad zum Programmordner (siehe `docs/mcp.md`). Der
  Eintrag kann auch anders heißen (bei älteren Installationen `ilias-lerner`); entscheidend ist der Pfad zu `server/mcp_server.py`.
- **Lösung:** Eintrag nach `docs/mcp.md` setzen, Claude Desktop mit ⌘Q beenden und neu öffnen.

### F18 · Seiten als Bild nicht verfügbar
- **Symptom:** `view_pages` meldet „nur in der Mac-App“.
- **Ursache:** Der Server läuft ohne macOS-Quartz (nicht am Mac oder ohne pywebview-Umgebung).
- **Prüfung:** Wird der MCP-Server mit dem Python aus `.venv` des Programmordners gestartet?
- **Lösung:** Pfad in `claude_desktop_config.json` auf `.venv/bin/python` des Programmordners setzen.

Wenn der Reader keine passende Übung findet, prüfe die nummerierten Aufgabenüberschriften
in einer textlesbaren Übungsdatei desselben Kurses. Wähle eine passende Vorlesungsseite oder gib einen Schwerpunkt an.

### F19 · Gemma antwortet nicht
- **Symptom:** KI-Aufträge mit Gemma scheitern.
- **Ursache:** Ollama nicht installiert, nicht gestartet oder Modell nicht geladen.
- **Prüfung:** `ollama list` im Terminal.
- **Lösung:** Ollama installieren und öffnen, `ollama pull gemma3:4b`; alternativ Google-AI-Key für Gemma.

### F20 · Office-Sperrdateien im Spiegel
- **Symptom:** (behoben am 30.11.2026) StudyHub-Seite lädt nicht, während PowerPoint/Word eine Datei offen hat.
- **Ursache:** `~$…`-Sperrdateien verschwinden zwischen Auflisten und Lesen.
- **Prüfung:** Installation älter als 30.11.2026?
- **Lösung:** Aktualisieren. Tritt es in neuer Version auf: Fehler melden.

### F21 · ecoreps: Anmeldung abgelaufen
- **Symptom:** ecoreps-Abgleich bricht ab mit „Bei ecoreps nicht angemeldet“ oder „ecoreps verweigert den Zugriff“.
- **Erkennung:** `ecoreps.*(nicht angemeldet|verweigert den Zugriff)`
- **Ursache:** Die gespeicherte Browsersitzung (`ecoreps/profile/` im Datenordner) ist abgelaufen, oder der Kurs ist für das Konto nicht freigeschaltet (HTTP 401/403).
- **Prüfung:** Ist der Kurs im Browser unter ecoreps.de mit demselben Konto sichtbar?
- **Lösung:** Einstellungen › ecoreps › Anmelden, im Fenster einloggen, dann erneut abgleichen. Das Fenster geht von selbst zur Anmeldeseite und schließt sich nach der Anmeldung. Profilordner nicht von Hand ändern.
- **Verwandt:** „ecoreps.de antwortet nicht“: Die Kursseite lud zweimal 30 Sekunden lang nicht (Protokoll `ecoreps: Kursseite lädt nicht`), meist die Internetverbindung. „noch ein ecoreps-Fenster von StudyHub offen“: altes Anmeldefenster schließen.

### F22 · ecoreps: Chrome fehlt, Chromium lädt nicht
- **Symptom:** ecoreps-Anmeldung oder -Abgleich meldet „Chromium konnte nicht geladen werden“.
- **Erkennung:** `ecoreps.*Chromium konnte nicht geladen werden`
- **Ursache:** Weder Google Chrome installiert noch Playwrights Chromium ladbar (kein Netz, kein Schreibrecht).
- **Prüfung:** Liegt `/Applications/Google Chrome.app` vor? Läuft `.venv/bin/python -m playwright install chromium` im Programmordner?
- **Lösung:** Google Chrome installieren (bevorzugt) oder den Befehl oben im Terminal ausführen.

### F23 · ecoreps: einzelne Kapitel fehlen
- **Symptom:** Nach dem ecoreps-Abgleich fehlen einzelne PDFs; die Meldung nennt „mit Fehler (siehe Protokoll)“.
- **Erkennung:** `ecoreps: \d{2}(\.\d{2})* .*: `
- **Ursache:** Ein Kapitel hatte eine unerwartete Form (z. B. „Kapitelantwort ohne sections“) oder ein Bild war nicht abrufbar. Andere Kapitel laufen weiter.
- **Prüfung:** Protokollzeile `ecoreps: <Nr Titel>: <Grund>`; Rohantwort unter `ecoreps/<kürzel>/chapters/<id>.json`.
- **Lösung:** Erneut abgleichen. Bleibt der Fehler, hat ecoreps die Schnittstelle geändert: Fehler mit der Protokollzeile melden, `server/ecoreps/parse.py` anpassen.

### F24 · ecoreps: PDF als „aktualisiert“-Kopie im Zielordner
- **Symptom:** Im Zielordner liegt neben einem ecoreps-PDF eine Kopie „… (aktualisiert TT.MM.)“.
- **Ursache:** Gewollt: ecoreps hat das Kapitel geändert, die Einstellung „Lösungen im PDF“ wurde umgestellt, oder ein Video wurde nachgeladen (die Videokarte verlinkt dann das lokale Video). Der Abgleich überschreibt im Zielordner nie, damit Notizen in der alten Fassung bleiben.
- **Prüfung:** Wurde die Einstellung „Lösungen im PDF“ geändert?
- **Lösung:** Alte Fassung bei Bedarf selbst löschen; sie wird nicht erneut kopiert.

### F25 · ecoreps: Abschrift fehlt oder Abgleich bricht mit „bei Claude anmelden“ ab
- **Symptom:** Der ecoreps-Abgleich meldet „Für die Abschrift bei Claude anmelden“, oder einzelne Kapitel stehen mit Abschrift-Fehler in der Liste; die PDFs haben keinen auswählbaren Text.
- **Erkennung:** `Claude: Anmeldung ungültig`
- **Ursache:** Der Schalter „Abschrift durch Claude“ ist an, aber Claude Code (Abo) ist nicht installiert, nicht angemeldet oder die Anmeldung ist abgelaufen (`claude auth status` meldet dann trotzdem „angemeldet“; erst der Aufruf antwortet „Login expired“, StudyHub merkt sich das in `KI/claude-anmeldung-abgelaufen` und zeigt „Anmeldung abgelaufen“); oder Claude hat für ein Bild keine Abschrift geliefert (Zeitlimit, Kontingent).
- **Prüfung:** Einstellungen › KI › Claude Abo: Status „angemeldet“? Liegen unter `ecoreps/<kürzel>/text/` Dateien?
- **Lösung:** Bei Claude anmelden (Einstellungen › KI › Claude Abo › Anmelden, danach „Prüfen“: ein kleiner Probeaufruf bestätigt die Anmeldung) und den Abgleich neu starten; fertige Abschriften bleiben im Cache, nur fehlende werden nachgeholt. Das PDF entsteht auch ohne Abschrift; sie wird beim nächsten Abgleich ergänzt.

### F26 · App bleibt hell, obwohl macOS auf „Dunkel“ steht
- **Symptom:** Finder und andere Apps sind dunkel, StudyHub zeigt helle Flächen.
- **Ursache:** Vor dem Dark Mode (Branch `ui/dark-mode`) kannte die Oberfläche nur das helle Farbschema. Seitdem folgt sie der Systemeinstellung über `prefers-color-scheme`; eine eigene Umschaltung in der App gibt es nicht.
- **Prüfung:** Systemeinstellungen → Erscheinungsbild. Bei „Automatisch“ wechselt StudyHub mit der Tageszeit. Ist die App aktuell (Farbwerte stehen in `ui/studyhub/css/styles.css`, Block `@media (prefers-color-scheme: dark)`)?
- **Lösung:** App aktualisieren und neu starten. Einzelne helle Stellen sind Farben, die noch nicht über CSS-Variablen laufen: in `styles.css` durch eine Variable ersetzen.

### F27 · ecoreps: Videos werden nicht geladen
- **Symptom:** Der ecoreps-Abgleich meldet „Video …: HTTP Error 403“, „weniger als 5 GB frei“ oder „zuerst einen Zielordner wählen“; unter `<Kurs>/ecoreps/Videos/` fehlt etwas.
- **Erkennung:** `ecoreps-Video `
- **Ursache:** 403: Vimeo liefert ecoreps-Videos nur mit der ecoreps-Seite als Referer aus; ändert ecoreps oder Vimeo das Verfahren, braucht yt-dlp ein Update. Platz: StudyHub lädt nicht, wenn danach weniger als 5 GB frei wären. Zielordner: Videos liegen nur dort, nie im Spiegel.
- **Prüfung:** Ist der Bereich in den ecoreps-Einstellungen angehakt? Steht das Video in `ecoreps/<kürzel>/videos.json` (dann gilt es als geladen, auch wenn die Datei gelöscht wurde)?
- **Lösung:** Platz schaffen oder Bereiche abwählen; bei 403 StudyHub aktualisieren (neues yt-dlp). Ein Video erneut laden: seinen Eintrag aus `videos.json` entfernen und abgleichen.

### F28 · Baustein fehlt oder antwortet „… ist ausgeschaltet“
- **Symptom:** Ein Knopf, Tab oder eine Seite (z. B. „Chat mit Claude“) fehlt; die API antwortet mit 404 und „<Name> ist ausgeschaltet“; nach einem Update fehlt ein alter Chat-Verlauf.
- **Erkennung:** `ist ausgeschaltet`, `bleibt aus, es fehlt`, `neuer Ort schon belegt`
- **Ursache:** Bausteine (`server/features/`) lassen sich einzeln abschalten (`config.json` → `features.<id>.enabled`); fehlt eine Fähigkeit der Plattform (`requires`), bleibt er aus. Beim ersten Start nach dem Update ziehen alte Daten in den Datenordner des Bausteins um (Chat: `KI/chat.json` → `chat/chat.json`; Bibliotheken: `bibliothek.sqlite3` → `libraries/bibliothek.sqlite3`, `bib_alarm` → `features.libraries.alarm`; Karteikarten: `karten.json` → `cards/karten.json`); lag dort schon eine Datei, liegt der alte Stand als `chat.json.alt` daneben.
- **Prüfung:** `features` in `/api/status`, `GET /api/features` (`enabled`, `active`, `missing`); `config.json` → `features`; `<id>/feature.json` (Datenstand); gibt es `<id>/*.alt`? Protokoll: `Bausteine: aus der bisherigen Installation übernommen`; jedes Schalten steht als `<Name>: ausgeschaltet (<Auslöser>)` darin, Auslöser `Einstellungen › Bausteine` oder `Startpaket „…“` (ältere Fassungen ohne Klammer). Nur diese beiden Wege schalten; der Server schaltet nie von selbst ab.
- **Lösung:** Baustein unter Einstellungen › Bausteine einschalten. Neuinstallationen starten ohne Bausteine (außer gewähltem Startpaket); Bestandsinstallationen behalten beim ersten Start Chat, Bibliotheken und Karteikarten. Wer im Assistenten „Nur Dateien“ gewählt hat, hat sie bewusst aus. Ausgeschaltete Bibliotheken halten ihren launchd-Job an; beim Einschalten läuft er wieder. Verlauf aus `chat.json.alt` nur nach Rückfrage mit `chat.json` zusammenführen.

### F29 · ecoreps: Klick auf die Videokarte öffnet kein Video
- **Symptom:** Klick auf „Video öffnen“ im PDF: Chrome/Safari meldet „Verbindung abgelehnt“ für `127.0.0.1:47123`, zeigt „Ungültiger Link“ (403) oder „Dieses Video ist (noch) nicht geladen“ (404).
- **Erkennung:** `ecoreps: Videolink ` (Video fehlt) bzw. `ecoreps: Linkdienst nicht gestartet` (Port belegt)
- **Ursache:** Die Karte verlinkt `http://127.0.0.1:47123/video/<kürzel>/<vimeo-id>?k=<schlüssel>`, weil Vorschau nur http(s)-Links öffnet (`file:`, relative Links und `studyhub://` lehnt sie ab, Mac-Test 17.12.). Den Port bedient der Linkdienst (`server/ecoreps/links.py`) nur, solange StudyHub läuft. 403: Schlüssel im Link passt nicht zum Eintrag „ecoreps-Linkschluessel“ im Schlüsselbund (gelöscht oder anderer Rechner). 404: Video nicht geladen (Bereich abgewählt, Schalter aus) oder Datei unter `<Kurs>/ecoreps/Videos/` gelöscht oder verschoben. Vorschau fragt vor dem Öffnen nach („In Google Chrome öffnen“); das ist gewollt.
- **Prüfung:** Läuft StudyHub? Belegt ein anderes Programm den Port (`lsof -iTCP:47123`)? Steht die Vimeo-ID in `ecoreps/<kürzel>/videos.json`, und liegt die Datei dort?
- **Lösung:** StudyHub starten bzw. das andere Programm beenden und StudyHub neu starten. Bei 403: PDFs neu setzen lassen (Einstellung „Lösungen im PDF“ einmal hin und zurück stellen, dann abgleichen). Fehlt das Video: Eintrag aus `videos.json` entfernen und abgleichen. Ersatzweg ohne Linkdienst: `Kursseite.html` im Kursordner unter `ecoreps/` per Doppelklick öffnen.

### F30 · ecoreps: Kursseite fehlt, ist leer oder Tab „ecoreps“ fehlt
- **Symptom:** Im Zielordner gibt es kein `<Kurs>/ecoreps/Kursseite.html`, Kapitel zeigen „Noch nicht abgeglichen“, Bilder fehlen, oder der Kurs hat in StudyHub keinen Tab „ecoreps“.
- **Erkennung:** `ecoreps: Kursseite`
- **Ursache:** Die Seite entsteht am Ende jedes ecoreps-Abgleichs nur aus gespeicherten Daten (`ecoreps/<kürzel>/`); ohne Zielordner wird keine Datei geschrieben. Kapitel ohne gespeicherte Rohantwort (Abgleich abgebrochen) erscheinen als „Noch nicht abgeglichen“. Der Tab braucht den eingeschalteten Baustein „ecoreps“ (Einstellungen › Bausteine) und einen Kursordner mit zugeordnetem und mindestens einmal abgeglichenem ecoreps-Kurs; außerdem lässt er sich je Fach ausblenden (Tab „+“ › Bausteine in diesem Fach, `config.json` → `features.ecoreps.kurse_aus`).
- **Prüfung:** Zielordner gesetzt? `ecoreps/kurse.json` ordnet den Kurs dem richtigen Kursordner zu? `ecoreps/<kürzel>/course.json` vorhanden? Baustein an?
- **Lösung:** „Im Browser öffnen“ im Tab „ecoreps“ schreibt die Datei neu, auch ohne Abgleich. Sonst Zielordner wählen und abgleichen; Baustein einschalten. Videos in der Seite spielen nur, wenn „Videos herunterladen“ an ist; sonst steht dort ein Link zu ecoreps.

### F31 · Versteckte `.…lock`- und `.…tmp`-Dateien im Datenordner
- **Symptom:** Im Datenordner liegen `.config.json.lock`, `.state.json.lock` o. ä.; selten eine `.<name>.json.<zufall>.tmp`.
- **Erkennung:** keine Meldung im Protokoll (gewollt).
- **Ursache:** Abgleich, App und MCP schreiben dieselben JSON-Dateien. Lese-Ändere-Schreib-Vorgänge sperren die Datei über die `.lock`-Datei daneben (`core.locked`, flock); jede Speicherung schreibt erst in eine eigene `.tmp`-Datei und ersetzt dann atomar. Eine `.tmp`-Datei bleibt nur nach einem harten Absturz mitten im Schreiben übrig; die eigentliche Datei ist dann unversehrt (alter Stand).
- **Prüfung:** Hängt ein Speichern (App reagiert bei Einstellungen nicht)? `lsof <Datenordner>/.config.json.lock` zeigt, welcher Prozess die Sperre hält.
- **Lösung:** `.lock`-Dateien nicht löschen (harmlos, werden wiederverwendet). Übrig gebliebene `.tmp`-Dateien dürfen weg. Hält ein hängender Prozess die Sperre, diesen beenden; die Sperre löst sich mit dem Prozessende.

### F32 · Eingang: Dateien bleiben unter „Wartet auf dich“
- **Symptom:** Abgelegte Dateien werden nicht einsortiert; unter „Wartet auf dich“ steht „KI nicht erreichbar“ oder kein Vorschlag.
- **Erkennung:** `Eingang: KI nicht erreichbar`
- **Ursache:** Kein KI-Anbieter eingerichtet (Claude-Abo nicht angemeldet, API-Schlüssel fehlt) oder die KI war unsicher (gescannte PDFs ohne Text, nichtssagender Dateiname). Unsicheres wartet absichtlich.
- **Prüfung:** `studyhub_status` → KI-Anbieter; Protokoll `ILIAS-Sync.log` nach „Eingang:“ durchsuchen; `eingang/eingang.json` im Datenordner (`fehler`, `vorschlag`).
- **Lösung:** KI unter Einstellungen einrichten und Dateien neu ablegen, oder Kurs und Kategorie auf der Seite „Eingang“ wählen und „Ablegen“ drücken.

### F33 · StudyHub startet ohne Fenster
- **Symptom:** Nach dem Öffnen von StudyHub erscheint kein Fenster und kein Dock-Symbol, nur ein Bücher-Symbol oben rechts in der Menüleiste.
- **Erkennung:** `config.json` → `"oberflaeche": "menueleiste"`; Start mit `--menueleiste`
- **Ursache:** Oberfläche „Nur Menüleiste“ (Einstellungen › Darstellung). Die App läuft, zeigt sich aber nur über das Menüsymbol; „StudyHub öffnen“ öffnet die Oberfläche im Standardbrowser.
- **Prüfung:** `GET /api/settings` → `oberflaeche`; läuft der Prozess (`.app.lock` im Datenordner mit Port und PID)?
- **Lösung:** Im Menü „Einstellungen …“ → Darstellung › Oberfläche „Fenster“, dann StudyHub über „Beenden“ schließen und neu öffnen. Ohne Menüsymbol (z. B. ältere macOS-Version): in `config.json` `oberflaeche` auf `fenster` setzen, nur nach Rückfrage.

### F34 · ecoreps-Anmeldefenster bleibt weiß und lädt minutenlang
- **Symptom:** Einstellungen › ecoreps › „Anmelden“ öffnet Chrome, die Seite bleibt weiß und lädt; die CPU ist ausgelastet.
- **Erkennung:** Aktivitätsanzeige, Spalte „Art“: das von StudyHub gestartete Chrome steht auf „Intel“, obwohl der Mac einen Apple-Chip hat.
- **Ursache:** StudyHub.app startet über ein Skript. Ohne `LSArchitecturePriority` in der `Info.plist` startet macOS es unter Rosetta, und Chrome erbt den Intel-Modus. Auch mit der Angabe kann macOS die App im Intel-Modus öffnen (Mac-Test 19.12.2026); deshalb startet das Skript Python über `arch -arm64`.
- **Prüfung:** `plutil -p ~/Applications/StudyHub.app/Contents/Info.plist` zeigt `LSArchitecturePriority` mit `arm64` zuerst; `Contents/MacOS/StudyHub` enthält `arch -arm64`.
- **Lösung:** StudyHub aktualisieren (`scripts/install.sh` baut die App neu) und neu starten.

### F35 · Eingangsordner: Datei wird nicht abgeholt
- **Symptom:** Eine Datei liegt im Ordner `<Zielordner>/Eingang` und verschwindet nicht.
- **Erkennung:** `bleibt im Eingangsordner`
- **Ursache:** App nicht geöffnet (der Ordner wird nur abgeholt, solange StudyHub läuft), Baustein „Eingang“ aus, Dateityp nicht erlaubt (z. B. Programme, Videos als Einzeldatei), Download noch nicht fertig (`.crdownload`, `.part`, `.download`) oder die Datei liegt in einem Unterordner.
- **Prüfung:** Einstellungen › Bausteine; Protokoll `ILIAS-Sync.log` nach „bleibt im Eingangsordner“ durchsuchen.
- **Lösung:** StudyHub öffnen und den Baustein einschalten; Unterordner als Ordner über „Eingang › Ordner wählen …“ übernehmen; nicht erlaubte Typen bleiben absichtlich liegen.

### F36 · Gleiche Versionsnummer nach einem Update
- **Prüfung:** Unter Einstellungen › Über die App die Build-Kennung vergleichen. Sie hängt vom Programmcode ab und kann sich auch bei gleicher Versionsnummer ändern.
- **Erkennung:** `gleiche Versionsnummer`
- **Ursache:** Mehrere Programmstände können dieselbe Versionsnummer haben.
- **Lösung:** Die Build-Kennung statt der Versionsnummer zur Unterscheidung der installierten Stände verwenden.

### F37 · Probeklausur findet keine nummerierten Aufgaben
- **Erkennung:** `Keine nummerierten Aufgaben mit lesbarem Text`
- **Ursache:** Der Kurs hat keine lesbaren Übungs- oder Altklausurdateien mit nummerierten Aufgabenüberschriften.
- **Lösung:** Ein passendes Übungsblatt oder eine Altklausur mit Text im Kurs ablegen. Nummern wie „1.“ und Bezeichnungen wie „Task 1“ werden erkannt, wenn ein Arbeitsauftrag folgt. Reine Überschriften fallen heraus; Scans brauchen eine Textfassung.

### F38 · Klausurstart wartet auf ein Layout oder einen Entwurf
- **Erkennung:** `Ein belegtes Klausurlayout und ein passender Entwurf sind erforderlich`
- **Ursache:** Für den Kurs fehlt die Vorlage oder ihr aktuelles Aufgabenformat passt nicht zum gespeicherten Entwurf.
- **Lösung:** Die Altklausur oder das Mock-Examen durch einen verbundenen KI-Client auswerten lassen und Layout samt Entwurf speichern. Danach im Kurs die Vorlage neu laden.

### F39 · ecoreps-Paket lässt sich nicht einlesen
- **Erkennung:** `kein StudyHub-ecoreps-Paket`, `neueren StudyHub-Fassung`, `ZIP-Datei ist beschädigt` oder `Beschädigt (Hash stimmt nicht)` in Einstellungen › ecoreps.
- **Ursache:** Falsche Datei, Paket aus einer neueren Version, beim Kopieren abgeschnittene ZIP (über 4 GB, Cloud-Ordner noch nicht fertig synchronisiert) oder einzelne Datei beschädigt.
- **Lösung:** Paket erneut vollständig kopieren (Größe vergleichen), StudyHub auf dem Zielrechner aktualisieren. Bei Hash-Fehlern lädt der Import den Rest trotzdem; erneut einlesen setzt fort, Vorhandenes bleibt unberührt. Ohne Zielordner werden Videos übersprungen: Zielordner wählen und erneut einlesen.

### F40 · „Dazu passt ecoreps-Kapitel“ fehlt oder der KI-Vorschlag scheitert
- **Erkennung:** Die Zeile unter der Vorlesung fehlt, oder „Aus der Datei ließ sich kein Text lesen“ beim KI-Vorschlag.
- **Ursache:** Die Zuordnung hängt am Dateiinhalt: Eine neue Fassung der Datei hat sie nicht mehr. Die Zeile erscheint nur bei lernbaren Dateien (PDF, Folien, Text) in Kursen mit abgeglichenem ecoreps-Kurs. Gescannte PDFs haben keinen Text für die KI.
- **Lösung:** Kapitel von Hand wählen („ecoreps-Kapitel zuordnen“ beim Darüberfahren) oder neu zuordnen. Ohne Anbieter oder Netz schlägt der KI-Vorschlag fehl; die Handauswahl geht immer.

### F41 · ecoreps lädt nach der Anmeldung nichts oder nur einen Kurs
- **Erkennung:** Angemeldet, aber keine neuen PDFs; in Einstellungen › ecoreps steht nur ein Kurs (z. B. FIMA).
- **Ursache:** StudyHub lädt nie von selbst (kein Hintergrund-Job, nicht Teil des ILIAS-Abgleichs). Es gleicht nur Kurse ab, die in `ecoreps/kurse.json` einem Kursordner zugeordnet sind, und nur auf Klick. Die Kursliste des Kontos (`ecoreps/meine-kurse.json`, aus `/v2/profile/courses`) holt StudyHub nach jeder Anmeldung und mit „Kurse suchen“; sie ordnet aber nichts selbst zu. Kurse mit abgelaufenem Zugang (`isPurchased` false) zeigt sie ohne „Übernehmen“: Kapitel ab dem zweiten antworten dort mit 403.
- **Lösung:** Unter „In deinem ecoreps-Konto“ den Kursordner prüfen und „Übernehmen“ (abgelaufene Kurse erst bei ecoreps reaktivieren, dann „Kurse suchen“), oder Kursadresse (`https://ecoreps.de/courses/course/<kürzel>`) und Kursordner unten eintragen und „Hinzufügen“, dann „Abgleichen“ in der Kurszeile oder ab zwei Kursen „Alle abgleichen“ (`POST /api/ecoreps/abgleich/alle`: nacheinander, Fehler eines Kurses stoppen die übrigen nicht, abgelaufene Anmeldung beendet den Lauf).

### F42 · Eingabefeld in Einstellungen › ecoreps verliert beim Tippen den Fokus
- **Erkennung:** Während ein ecoreps-Abgleich läuft, springt der Cursor aus „Kursadresse“ oder „Kursordner“, die Vorschlagsliste schließt sich.
- **Ursache:** Die Karte holt während einer Aufgabe alle 2 Sekunden den Stand und zeichnete die Seite neu.
- **Lösung:** Seit H57 wartet das Neuzeichnen, solange ein Textfeld den Fokus hat, und übernimmt getippte Werte (`neuZeichnenMitEingaben()` in `ui/studyhub/js/einstellungen.js`). Ältere Fassung: Abgleich fertig laufen lassen oder anhalten, dann eintragen.

### F43 · ecoreps: einzelne Kapitel gesperrt (HTTP 403) oder gebremst (HTTP 429)
- **Erkennung:** Im Ergebnis „n mit Fehler“, im Protokoll `bei ecoreps gesperrt (HTTP 403), übersprungen` bzw. `gebremst (HTTP 429), warte … s`.
- **Ursache:** ecoreps sperrt manche Kapitel je Konto (z. B. „Altklausuren nach Thema“, „Lernpläne“, Kurse mit abgelaufenem Zugang); nach rund 30 schnellen Abrufen bremst ecoreps.
- **Lösung:** Nichts tun: Gesperrte Kapitel werden übersprungen, der Rest lädt. 15 gesperrte Kapitel hintereinander bedeuten seit H60: Zugang zum Kurs abgelaufen, nur Vorschau-Kapitel frei (QM und VWL am 21.12.: genau 5 Kapitel, dann nur 403, obwohl der Kurs auf der Webseite noch aufgeht). Meldung „Zugang zum Kurs bei ecoreps abgelaufen …“; die Anmeldung bleibt gültig, „Alle abgleichen“ macht mit dem nächsten Kurs weiter. Lösung: auf ecoreps.de „Kurs reaktivieren“. `isPurchased: false` in der Kursliste ist dafür ein verlässlicher Hinweis. Bei 429 (ecoreps schickt kein Retry-After) wartet StudyHub 1 Minute, dann 15 Minuten, dann je 1 Stunde (höchstens 6, Hinweis „Pause bis …“ in der Karte) und macht am selben Kapitel weiter; erst danach endet der Lauf mit „ecoreps sperrt weiter“ (Stand gespeichert). Grundtempo seit H59: 3,5 s je Abruf (~17/min), nach jedem 429 doppelt so langsam bis 8 s. Verbindungsfehler (ETIMEDOUT) werden nach 15 s einmal wiederholt. „Anhalten“ beendet jede dieser Wartezeiten innerhalb von 5 s. Bei HTTP 401 liest StudyHub den Zugangstoken einmal neu von der Kursseite, erst danach heißt es „Anmeldung abgelaufen“. Beobachtet 20.12.: kurze Bremsen ab ~75 Abrufen am Stück, nach ~2.000 Abrufen am Tag über eine Stunde Sperre; große Kurse können sich daher über mehrere Tage verteilen. Vor H57 brach ein einzelnes gesperrtes Kapitel den ganzen Kurs mit „Anmeldung abgelaufen“ ab; neu anmelden half dann nicht. „Kursliste“: Kurse mit `isPurchased` false laden nur die Vorschau-Kapitel; sie lassen sich mit Hinweis übernehmen.

### F44 · ecoreps-Videos brauchen zu viel Platz
- **Erkennung:** „Videos: weniger als 5 GB frei, Laden angehalten“ oder die Platte läuft voll (QM in voller Auflösung rund 7 GB).
- **Ursache:** yt-dlp lud bis H58 immer die beste Qualität (meist 1080p).
- **Lösung:** Einstellungen › ecoreps › „Videoqualität“ (360p, 540p Standard, 720p, beste; fehlt die Stufe, nimmt StudyHub die beste bis zur nächsthöheren, z. B. 720p statt 540p; `einstellungen.json` → `videoqualitaet`). Gilt nur für neu geladene Videos; schon geladene in hoher Qualität löschen und neu abgleichen, falls Platz gebraucht wird. Bereiche einzeln abwählen spart zusätzlich.

### F45 · Probeklausur zeigt Feedback erst nach Abgabe
- **Erkennung:** `Im Klausurmodus erscheint Feedback erst nach der Abgabe`
- **Ursache:** Der Versuch wurde als zeitgesteuerte Klausur gestartet. Der Modus gilt für den gesamten Versuch.
- **Lösung:** Die Klausur abschließen und vor dem nächsten Start „Sofortfeedback“ wählen.

### F46 · Altklausurfrage bleibt unbewertet
- **Erkennung:** `Für diese Aufgabe ist kein belegter Lösungsschlüssel hinterlegt`
- **Ursache:** Die Originalaufgabe wurde ohne eindeutigen Multiple-Choice-Lösungsschlüssel importiert.
- **Lösung:** Den offiziellen Schlüssel auf der PDF-Lösungsseite prüfen und die Altklausur mit diesem Beleg aktualisieren.

### F47 · Externer Klausurimport fehlt in der Übersicht
- **Symptom:** Ein MCP-Client sieht die gespeicherte Altklausur, die bereits geöffnete Übersicht zeigt noch den alten Stand.
- **Ursache:** Der allgemeine Datenabruf umfasst den separaten Klausurstand nicht. Früher blieb dieser nach dem ersten Öffnen im Kurs zwischengespeichert.
- **Lösung:** Die sichtbare Übersicht aktualisiert sich bei Rückkehr und alle 30 Sekunden. Während eines Versuchs oder bei geöffnetem „Erweitert“ pausiert der automatische Abruf. Bei Bedarf dort „Vorlage neu laden“ wählen. Bleibt der Eintrag aus, Kurs und Ergebnis von list_past_exams prüfen.

### F48 · Aufgabenpool einer vorhandenen Klausur fehlt
- **Symptom:** Die Altklausur erscheint in der Übersicht, read_task_pool meldet einen älteren Eintrag.
- **Ursache:** Ältere Archive haben noch keine Aufgaben-IDs. Ein Lesezugriff über MCP verändert keine Daten.
- **Lösung:** Die vollständige Klausur aus dem ursprünglichen Import erneut speichern oder beim nächsten regulären Üben automatisch ergänzen lassen. Nicht aus der schlüssellosen Leseansicht neu aufbauen.

### ILIAS zeigt die VPN-Hinweisseite (H63)

Bei einem erkannten Hinweis bleibt der Abgleich als `vpn_pending` vorgemerkt. Im Uni-VPN oder Campusnetz StudyHub geöffnet lassen. Die App prüft alle zwei Minuten, der reguläre Hintergrundjob zu seinen üblichen Zeiten. Eine unbekannte Antwort nach erkannter Sperre löst keine Anmeldung aus. Falls der Browser ILIAS öffnet und die Pause bleibt, die Seitenmerkmale in `core/ilias_vpn.py` mit künstlichen Testdaten überprüfen. Das Datum allein sperrt keinen Zugriff.

Bleibt die Pause trotz verbundenem VPN bestehen, meldet `ilias_vpn.probe()` vermutlich `unknown`. So war es am 26.12.2026: Der Anmeldeserver `idp.uni-mannheim.de` nutzt ein HARICA-Zertifikat, dessen Wurzel in `/etc/ssl/cert.pem` von macOS 14 fehlt, und antwortet ohne Sitzungscookies mit HTTP 500. Seitdem prüft die Abfrage zusätzlich gegen `certifi` und behält Cookies für die Dauer der Abfrage im Speicher.

### Uni-VPN verbindet sich nicht automatisch (H72)

- **Voraussetzung:** Cisco Secure Client installiert, Einstellungen › Uni-VPN › „Automatisch verbinden“ an. Verbunden wird nur, wenn der Abgleich die Sperrseite erkennt, höchstens alle 10 Minuten.
- **„Die Uni hat die VPN-Anmeldung abgelehnt“:** Das Passwort wird je Versuch nur einmal gesendet, danach ist die Automatik aus. Bei eigenem WLAN-/VPN-Passwort dieses in der Karte „Uni-VPN“ speichern, sonst den ILIAS-Zugang prüfen, dann wieder einschalten.
- **„Der Cisco-Client hat eine Rückfrage“:** Einmal selbst im Cisco-Client verbinden. StudyHub bestätigt keine Zertifikate oder Hinweise.
- **Anzeige „Uni-VPN verbunden“ fehlt trotz Verbindung:** StudyHub liest `vpn state` des Cisco-Clients (höchstens 30 s alt). Bei anderem VPN-Programm, Campusnetz oder eduroam erscheint die Anzeige nicht.
- **Texte des Clients geändert:** Muster `STATE`, `PROMPT`, `CHOICE` in `core/uni_vpn.py` mit dem Ersatzprogramm in `tests/test_uni_vpn.py` anpassen. Die Ausgabe des Clients nie protokollieren.

### Heute lernen fehlt oder eine Einheit ist veraltet

Reader und aktuelles Semester prüfen. Die Startseite berücksichtigt Kurse mit indexierten
Originalaufgaben mit Optionen und belegter Lösung. Ohne neue oder fällige Aufgaben
bleiben die Zeitknöpfe ausgeblendet. Nach einem geänderten Import die betroffene Einheit
über neue refs zusammenstellen. Nie alte refs manuell auf eine andere Revision umschreiben.

### Update wird nicht angeboten (H65)

Die App braucht einmalig einen Installer mit Update-Unterstützung. Die Versionsfolge steht
in SEQUENCE.txt. Ohne gültige Drive-Berechtigung und signierte Metadaten gibt es keinen
Installationsknopf. Ein Abgleich oder eine zeitgesteuerte Prüfung blockiert den Neustart.
Bis Version 1.2.78 bot die Karte auch ohne neue Fassung ein Update ohne Versionsnummer an
(„StudyHub ist verfügbar“); der Klick endete mit „Installation abgebrochen“, im Protokoll
`App-Update: ValueError`. Die Installation war dabei unversehrt (H77). Seitdem nennt die Karte
den Grund, das Protokoll zusätzlich die fehlgeschlagene Prüfung.
Das Installationsprotokoll und die letzte Programmversion liegen unter
`~/Library/Application Support/StudyHub/Update-*/`. Der Lernordner bleibt getrennt.

In Einstellungen unter Softwareupdate „Mit Google verbinden“ wählen und das eingeladene
Konto verwenden. Falls Google die Dateiauswahl öffnet, nur StudyHub-Startpaket.zip wählen.
„Google trennen“ entfernt die Anmeldung auf diesem Mac. Den Zugriff bei Google separat
im Konto widerrufen. Den Anmeldedienst aus tools/updates_worker.mjs als _worker.js auf
Cloudflare Pages bereitstellen. Die verschlüsselte Variable STUDYHUB_UPDATES enthält
client und picker. Keine Token oder Schlüssel ins Repository schreiben. Bei Fehler 1010
die Clientkennung der HTTP-Anfrage prüfen.

### F49 · Aufgabenpool fehlt oder eigene Aufgabe wird nicht geteilt
- **Erkennung:** `steht fast wörtlich in`
- **Ursache:** Der Tab erscheint nur bei aktivem Reader und eingetragener Dienstadresse. Zurückgehaltene Aufgaben stimmen zu mindestens 70 % mit einer Seite der Kursunterlagen überein.
- **Lösung:** Reader einschalten bzw. den Dienst nach `docs/aufgabenpool.md` einrichten. Abgeschriebene Aufgaben bleiben absichtlich lokal; nur eigenständige Aufgaben teilen.

### Probeklausur-Entwurf wird abgelehnt oder gilt als unsicher (H74)

„Die Musterlösung geht rechnerisch nicht auf“: Ausdruck und angegebener Wert in `rechnungen` oder beide Seiten einer
Kontrollgleichung passen nicht zusammen. Rechnung korrigieren, nicht die Toleranz erhöhen. Erlaubt sind Zahlen, frühere
Namen desselben Falls, + - * / ** und einfache Funktionen, `^` nicht. „Musterlösung unsicher“ auf der Kachel: Die
Zweitlösung weicht ab. Mit `read_exam_check` ansehen, nachrechnen und mit `ersetzt` korrigieren. Danach ist der
Entwurf wieder ungeprüft.

Bricht „Auswerten“ oder „Lösungen prüfen“ am Nutzungslimit der KI ab, bleiben fertige Teilantworten in
`reader/ki-zwischenstand.json`. Nach der Rücksetzzeit denselben Knopf erneut drücken, es wird nur Fehlendes angefragt.

Ist eine KI-Antwort unvollständig oder nicht zuzuordnen (z. B. mehrere Einträge zu einer Aufgabe mit Teilen (i) und
(ii)), fragt StudyHub einmal neu. Bleibt sie bei „Lösungen prüfen“ unbrauchbar, stehen nur diese Aufgaben als
„Noch ungeprüft“ auf der Kachel. Erneut starten fragt nur sie nach.

### Klausur auf Papier oder iPad: Bogen, Abgabe, Handschrift (H75)

- „Für die PDF wird Google Chrome gebraucht“: Der Bogen wird mit dem installierten Chrome gedruckt. Chrome installieren und
  neu starten. Der Versuch wurde nicht angelegt, es geht nichts verloren.
- Beschriebene Klausur wird nicht gefunden: Die Kennung `SH-…` muss im Dateinamen stehen und die Datei im angezeigten
  Ordner liegen. iCloud lädt manchmal verzögert. Nach „Vom iPad per AirDrop abgeben“ sucht StudyHub auch in
  „Downloads“, dort genügt die gedruckte Kennung in der PDF. Fotos und Altklausuren ohne Kennung im Namen erkennt es
  nicht. Fehlt die Erlaubnis: Systemeinstellungen › Datenschutz & Sicherheit › Dateien & Ordner › StudyHub. „Datei auswählen“ oder Ziehen ins Fenster geht immer.
- „Gemma liest keine Handschrift“: unter Einstellungen › KI einen anderen Anbieter wählen.
- Abschrift falsch oder leer: vor der Bewertung im Fenster korrigieren oder „Noch einmal lesen“. Bewertet wird nur der Text.
  Stiftstriche fehlen auf dem Seitenbild: In der Notiz-App als „reduzierte“ PDF exportieren oder Fotos abgeben.
- „Auf diesen Seiten ist keine Schrift zu sehen“: Die abgegebene PDF ist der leere Bogen, die Notiz-App hat die Striche
  nicht mitgespeichert. Neu exportieren oder Fotos abgeben.
- „Hier ist kaum Schrift zu sehen“: Hinweis, keine Sperre. Der Bogen gleicht fast der leeren Vorlage. Stimmt die Abgabe
  (z. B. nur wenige Kreuze), einfach weitermachen.
- Bewertung falsch: in der korrigierten Klausur „Einspruch“ wählen. Die Aufgabe wird einzeln neu bewertet. Ändert sich
  dabei etwas, werden spätere Unterfragen desselben Falls auf Folgefehler geprüft und mit Vermerk angepasst.
- Auswahl „Papier und iPad“ fehlt: In diesem Kurs ist noch ein Versuch offen, auch wenn seine Zeit abgelaufen ist.
  Auswerten oder in der Übersicht „Verwerfen“. Verworfene Versuche zählen nicht in der Rangliste.
- „Aufgaben und Lösungen auf denselben Seiten“: Diese Altklausur lässt sich nicht ohne Lösungen drucken.

### F50 · Folien im Reader werden beim schnellen Blättern weiß, die App reagiert nicht mehr
- **Ursache:** Bis H88 lud jede Tastenwiederholung die PDF in einem neuen Rahmen und entfernte den alten, der noch lud. WebKit
  (das Mac-Fenster) bleibt dabei dauerhaft hängen.
- **Lösung:** App beenden und neu starten, dann aktualisieren. Im Code gilt: einen PDF-Rahmen nie entfernen oder umhängen,
  solange er lädt (`READER.rahmenNeu`, `READER.huelleWeg` in `ui/studyhub/features/reader.js`).

### Tab „Fragen“ im Reader fehlt oder antwortet zur falschen Seite (H80)
- **Tab fehlt:** Der Baustein „Chat mit Claude“ ist aus (Einstellungen › Bausteine) oder in diesem Fach abgeschaltet (Tab „+“ im Kurs).
- **Antwort passt nicht zur Seite:** Es gilt die Seitenzahl im Feld über dem Gespräch, nicht die Stelle, an die in der PDF gescrollt wurde. Gemeint
  ist die Seite der PDF; die auf der Folie gedruckte Nummer kann abweichen.
- **„Dieses Dokument ist gescannt …“:** „Ganzes Dokument“ braucht eine Textfassung. Fragen zu einer einzelnen Seite gehen trotzdem, außer mit
  Gemma (liest keine Bilder).
- **„Ohne Bild der Seite beantwortet“:** Die Seite ließ sich nicht als Bild erzeugen; Formeln und Grafiken können in der Antwort fehlen.
- **Falsches Thema im Lernstand:** Die Zuordnung ist vermutet und unter „Meine Fehler“ › Lernstand änderbar.
