# Issue-Liste

Arbeitspakete aus der Entstehung der App (Hackathon `H1`–`H11`, Weitergabe `W1`–`W5`) und die
ursprüngliche Roadmap. Bereiche: A Kern und Integration (`core/`), B KI (`ki/`), C Oberfläche (`ui/`),
D Integrationen (`int/`). Stretch-Ziele sind mit ⭐ markiert.

---

## Hackathon

### H1 · Start: Umgebung und Merge des MVP
**Verantwortlich:** A (alle wirken mit) · **Abhängigkeiten:** keine

- [ ] `phase-5/hackathon-mvp` ist in `main` gemerged, die CI ist grün.
- [ ] Alle vier haben Schreibzugriff, `bash scripts/setup.sh` ausgeführt und die Demo läuft (`--demo`).
- [ ] Alle haben Zugang zu Claude (eigener API-Key oder `ant auth login`).

### H2 · Echter ILIAS-Abgleich
**Verantwortlich:** A · **Review:** D

- [ ] Login mit echter Uni-ID über Einstellungen › ILIAS-Zugang klappt.
- [ ] Erster Abgleich lädt Dateien in den Zielordner; sie erscheinen unter „Dateien“.
- [ ] Gefundene Fehler als Issue oder Fix mit Test.

### H3 · ChatGPT als dritter KI-Anbieter
**Verantwortlich:** B · **Review:** A

- [ ] `_openai()` in `server/ai.py` mit derselben Rückgabe wie `_claude()` (`output, meta`).
- [ ] API-Key über `keyring` (Konto „OpenAI-API-Key“), Eingabe in den Einstellungen.
- [ ] Modellname und SDK-Aufruf nach aktueller OpenAI-Dokumentation; neue Abhängigkeit vorher abgestimmt.
- [ ] Test mit ersetztem Anbieter (kein echter Aufruf in der CI).
- [ ] Anbieter erscheint in `/api/ai/providers` und im Auswahlmenü (mit C abstimmen).

### H4 · Bessere Prompts und Ausgaben
**Verantwortlich:** B · **Review:** C

- [ ] Zusammenfassung und Karten an 3 echten Vorlesungs-PDFs geprüft und Prompts angepasst.
- [ ] Gescannte Folien (ohne Text) einmal mit Claude getestet.
- [ ] ⭐ Fragen über einen ganzen Kurs (alle Dokumente), mit Quellenangabe pro Antwort.

### H5 · Oberfläche: Feinschliff und erster Start
**Verantwortlich:** C · **Review:** A

- [x] Einrichtungs-Assistent beim ersten Start (Zugang → Kurse → Zielordner → KI), erneut startbar in den Einstellungen.
- [ ] Ladezustände und Fehlermeldungen überall verständlich.
- [ ] PDF-Vorschau im nativen Fenster geprüft.
- [ ] ⭐ App-Icon
- [x] ⭐ Tastaturkürzel: ⌘1–5 Ansichten, ⌘R abgleichen, ⌘F suchen, ⌘, Einstellungen
- [x] StudyHub skaliert in normalen Fenstergrößen (980–1320 px) ohne Überlauf
- [x] Karteikarten mit gespeichertem Lernstand (SM-2), nur fällige Karten
- [x] Anki: Deck übernehmen und Karten senden (AnkiConnect), Textdatei importieren/exportieren
- [x] Eigene Zusammenfassungen schreiben oder hochladen; PowerPoint und Word für KI lesbar
- [x] Klausurtermine von Hand eintragen
- [x] Bibliotheken: Auslastung der UB-Bereiche live und als Verlauf je Wochentag/Stunde (eigene Messungen)

### H6 · reMarkable echt testen
**Verantwortlich:** D · **Review:** B

- [ ] Original-PDF und Lernkarten-PDF kommen auf dem Tablet an (USB-Webinterface oder reMarkable-App).
- [ ] Fehlermeldung, wenn kein Weg verfügbar ist, ist verständlich.

### H7 · Telegram interaktiv
**Verantwortlich:** D · **Review:** B

- [ ] Telegram in der App verbunden und getestet.
- [ ] Nach fertiger Zusammenfassung optional automatisch an Telegram.
- [ ] ⭐ Bot-Befehl `/karte` schickt eine zufällige Lernkarte, Antwort als Spoiler.
- [x] Bot-Befehl `/bib` (Auslastung der Bibliotheken) und Meldungen „voll / wieder Platz“; Einrichtung auf der Seite „Bibliotheken“ (am Mac noch nicht live getestet)

### H8 · Demo und Pitch
**Verantwortlich:** A · **Review:** alle

- [x] Demo-Ablauf (3 Minuten), Pitch-Text und Antworten auf Jury-Fragen: `docs/DEMO.md`
- [ ] Demo zweimal auf dem Präsentations-Mac geprobt
- [ ] Backup-Video der Demo, falls das WLAN ausfällt.
- [ ] Demo nutzt vorab geladene Dateien, nicht Live-ILIAS.

### H10 · Sprechender Study-Tutor (ElevenLabs)
**Verantwortlich:** B · Doku: `docs/tutor/`

**Stand 11.11.2026:** aus `main` entfernt (selten genutzt), vollständig erhalten im Branch `archiv/sprachtutor`.

- [x] Material und Fragen (SQLite/FTS5), Bewertung, Rückfragen mit Quelle
- [x] Gehirn wählbar: Gemma (Standard), Claude, ChatGPT
- [x] Push-to-Talk (im Browser) und Vorlesen über ElevenLabs
- [ ] Live-Test mit ElevenLabs-Key
- [x] ⭐ ElevenLabs Agent (Gesprächsmodus), Branch `ki/elevenlabs-agent`; Live-Test offen
- [x] Feste Demo-Fragen für `--demo`
- [x] Fragen automatisch im Hintergrund (Gemma) für alle Kursdateien, Karte auf der Übersicht
- [x] Freies Lerngespräch per Push-to-Talk (eigene Fragen aus dem Material, Hinweise, Erklärungen, Themenwechsel), alte Tutor-Ansicht und StudyHub

### H11 · ⭐ MCP-Server für Claude Desktop (Claude-Abo statt API-Key)
**Verantwortlich:** C · Doku: `docs/mcp.md` · vorgezogen aus der Roadmap (Punkt 4)

**Stand 11.11.2026:** ersetzt durch H13 (Claude-Abo über Claude Code headless); MCP-Server und Abhängigkeit `mcp` entfernt.

- [x] `server/mcp_server.py` (stdio): Kurse, Dateien, Dateitext, StudyHub-Stand lesen
- [x] Schreiben nur in den KI-Cache: `save_thema`, `save_flashcards`; erscheint in StudyHub
- [x] Tests ohne Netz, inklusive stdio-Durchlauf
- [x] Knopf „✦ Claude“ in StudyHub: neuer Chat in Claude Desktop als Lerncoach, dazu MCP-Prompt `lerncoach`
- [ ] Live-Test in Claude Desktop
- [ ] Neue Abhängigkeit `mcp` im Team bestätigt

### H13 · Claude-Abo headless statt MCP, Markdown-Fassungen, Kurs-Skills mit KI
**Branch:** `ki/claude-headless`

- [x] Anbieter „Claude (Abo)“ über `claude -p` (Claude Code), Standard für alle KI-Funktionen
- [x] Anmeldung und Status in Einstellungen › KI und im Einrichtungsassistenten
- [x] Markdown-Fassung jedes Dokuments (ILIAS und eigene), im Hintergrund; gescannte PDFs überträgt Claude
- [x] Formelsammlung, Mindmap, Glossar, Übungsaufgaben mit KI über alle Kursunterlagen
- [x] MCP-Server, Knopf „✦ Claude“ und Abhängigkeit `mcp` entfernt
- [ ] Live-Test mit angemeldetem Claude-Abo auf dem Mac (Zusammenfassung, Karten, alle vier Skills, gescannte PDF)

### H14 · Chat mit Claude zum Dokument oder Kurs
**Branch:** `ki/chat`

- [x] Panel rechts, auf jeder Seite über die Top-Bar erreichbar; zeigt den geltenden Kontext („Kontext: Kurs · Datei“)
- [x] Kontext folgt der Ansicht: Lernthema im Tab „Zusammenfassung“ → dieses Dokument, sonst der ganze Kurs
- [x] Antworten nur aus dem Material, mit Quellen „Datei, S. n“; Folgefragen über den Verlauf
- [x] Große Kurse: Claude liest die Markdown-Dateien selbst (Read, nur Markdown-Ordner des Kurses); andere Anbieter gekürzt
- [x] Verlauf pro Kurs bzw. Dokument dauerhaft in `KI/chat.json`, löschbar
- [x] Tests mit ersetztem Claude-Aufruf (`tests/test_chat.py`)
- [ ] Live-Test mit angemeldetem Claude-Abo auf dem Mac (Dokument, kleiner Kurs, großer Kurs)

### H15 · MCP-Server für Claude Desktop wiederherstellen
**Branch:** `ki/mcp-server`

- [x] `server/mcp_server.py` aus H11 zurück, Lerncoach-Prompt im Server selbst (ohne Claude-Desktop-Knopf)
- [x] Abhängigkeit `mcp` wieder in `pyproject.toml`/`uv.lock`, Lizenz in `THIRD_PARTY_NOTICES.md`
- [x] Tests `tests/test_mcp_server.py` laufen gegen den aktuellen Stand
- [x] `docs/mcp.md`: Einrichtung von Hand
- [ ] Live-Test in Claude Desktop auf dem Mac

### H16 · Projektpaket und KI-Einweisung für Claude
**Branch:** `ki/projektpaket`

Schritt 1 · KI-Einweisung
- [x] `docs/ki-einweisung.md`: was StudyHub ist, Orte, Zusammenhang, Werkzeuge, was eine KI ändern darf (inkl. Patch-Sicherung, weil Updates den Programmordner ersetzen)
- [x] `docs/fehlerbilder.md`: Katalog F01–F20 mit Erkennungsmustern für die Diagnose
- [x] `server/ki_kontext.py` + MCP-Werkzeuge `studyhub_guide`, `studyhub_status`, `studyhub_diagnose`, `read_learning_profile`, `update_learning_profile`, `log_change`
- [x] Daten unter `<Datenordner>/projektpaket/` (künftiger Baustein „projektpaket“), kein Zugriff auf den Schlüsselbund
- [x] Tests `tests/test_ki_kontext.py`, `tests/test_mcp_server.py`
- [ ] Live-Test in Claude Desktop auf dem Mac (neue Instanz: Einweisung, Diagnose, Lernprofil)

Schritt 2 · Projektpaket je Kurs
- [x] `server/projektpaket.py`: feste Anker je Datei (`anker.json`, Nummer aus dem Dateinamen), Seiten `F`/`S`, Aufgaben `A2b` (heuristisch)
- [x] Paket in `<Zielordner>/<Kurs>/Projektpaket/`: INHALT.md, STUDYHUB.md, KURS.md, Markdown/ vollständig (leere Seiten mit Hinweis), Originale/ nur für fehlende oder veraltete Dateien
- [x] MCP `get_course_index`, `get_slide`, `get_task`, `build_project_package`; Auffrischen vorhandener Pakete im Hintergrund, Anker ziehen beim Umbenennen mit
- [x] Tests `tests/test_projektpaket.py`
- [ ] Am Mac: Paket für einen echten Kurs erzeugen, Kursordner in ein Claude-Projekt laden, Zitate mit Ankern prüfen

Nachbesserung aus dem Praxistest (16.12., FIMA und QM)
- [x] Anker-Präfixe getrennt: Ü Übungsblatt, L Lösung, T Tutorium, K Klausur; Organisatorisches (Deckblatt, Raumplan, Links) nach D; D/E fortlaufend; alte `anker.json` einmal neu vergeben
- [x] Aufgaben auch „2. Aufgabe“, „A2:“, römisch „II:“, in allen Dateiarten außer Vorlesungen; Wiederholungen als „(Fortsetzung)“, `get_task` fasst zusammen
- [x] `get_task` ohne angefangene Folgeseite; INHALT.md mit Ordner bei gleichen Dateinamen, `Originale/` nur erwähnt, wenn vorhanden
- [x] Diagnose: Abgleich-Fehler vor dem letzten erfolgreichen Abgleich nicht mehr als Warnung (`Bereich: Abgleich`)
- [ ] Am Mac: Paket für FIMA und QM neu erzeugen, Aufgaben in Tutorium_2, Zusätzliche Aufgaben_1, Lösungsfolien Übung_2, QM Übung 1 prüfen

Schritt 3 · Oberfläche
- [x] Tab „Dokumente“: Knöpfe „Projektpaket für Claude“ und „Im Finder zeigen“ (`POST /api/projektpaket`, `/api/projektpaket/zeigen`)
- [x] Anker je Datei in der Dateiliste (`/api/studyhub` liefert `anker`)
- [x] Anleitung: Abschnitt „Projektpaket für Claude“; Test der Endpunkte
- [ ] Am Mac: Knopf, Finder, Darstellung im Dark Mode

### H17 · Phase 1, PR 1: Plattformschicht (Gerüst)
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“, Plattformplan Schritt 1

- [x] `core/app_platform/` mit macOS-, Null- (Linux/Tests) und Windows-Backend (Gerüst)
- [x] Sperren (`fcntl`) in `main.py`, `server/app.py`, `core/sync.py`, `core/cli.py` über `try_lock`/`is_locked`
- [x] `open`, `open -R`, `osascript` (Mitteilung, Hinweis, Ordnerauswahl, Terminal) über die Plattformschicht
- [x] `os.getuid()` auf Modulebene (`core/schedule.py`, `server/libraries.py`) über `launchd_domain()`
- [x] Tests öffnen nie Finder oder Dialoge (`STUDYHUB_PLATFORM=null`), Windows-Backend lädt ohne `fcntl`
- [ ] Am Mac: Abgleich, „Im Finder zeigen“, Mitteilung, Zweitstart-Hinweis, Claude-Anmeldung im Terminal

### H18 · Phase 1, PR 2: gemeinsamer Planer für Hintergrund-Jobs
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“, Plattformplan Schritt 2

- [x] `Job` (Programm, Takt oder Uhrzeiten, Protokoll) und Planer in `core/app_platform/`: `install_job`, `reload_job`, `pause_job`, `remove_job`, `job_active`, `job_current`
- [x] `core/schedule.py` (Abgleich) und `server/libraries.py` (Bibliotheks-Messung) nutzen den Planer, kein `launchctl` mehr außerhalb von `app_platform`
- [x] Plist bytegleich zur bisherigen (Test), damit Updates keinen Job unnötig neu laden
- [x] `capabilities()` und `downloads_dir()`; `/api/status` meldet Plattform und Fähigkeiten (Grundlage für `requires` der Bausteine)
- [x] Tests legen Jobs nur im Testordner an (`STUDYHUB_JOBS_DIR`), Null-Backend merkt sich geladene Jobs
- [ ] Am Mac: Zeitplan ein, ändern (30/60 Min.), pausieren, wieder ein; Bibliotheks-Messung ein/aus; `launchctl print gui/$UID/local.ilias-sync` zeigt den Job

### H19 · Phase 1, PR 3: Bausteinvertrag im Code
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“, Doc „Bausteinvertrag“

- [x] `server/features/contract.py`: `Feature` (Art, Router, Daten-Version, Hooks, `requires`, ab Werk aus) und `Context`
- [x] Registry `server/features/__init__.py`: Prüfung beim Start (ID, Art, Token auf jeder Route, doppelte Telegram-Befehle), Router immer eingehängt
- [x] Ein/Aus ohne Neustart: ausgeschaltet 404, kein Thread, Telegram-Befehl antwortet mit Hinweis; fehlende Fähigkeit hält aus
- [x] Lebenszyklus: `migrate` einmal je Daten-Version (`APP_DIR/<id>/feature.json`), `start` im eigenen Thread mit Fehlerfang, Hooks Kurs umbenannt und Übersicht
- [x] `server/deps.py`: Token-Prüfung, `mirror_path()`, `mirror_files()`, `require_course()`, KI-Wahl aus `app.py` herausgelöst
- [x] `/api/status` liefert die eingeschalteten Bausteine
- [x] Vertragstests: Token auf jeder `/api`-Route, keine Querimporte (AST), Schalter, Migration, Threads
- [ ] Am Mac: App startet und verhält sich wie vorher (noch kein Baustein registriert)

### H20 · Phase 1, PR 4: Bausteine in der Oberfläche (UI-Basis)
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“, Doc „Bausteinvertrag“ (UI-Vertrag)

- [x] `ui/studyhub/js/features.js`: `FEATURES.register()` mit Kurs-Tabs, Übersichts-Kacheln, Seiten, Panels, Aktionen, Tastenkürzeln, Tour-Schritten
- [x] `app.js` liest Tabs, Kacheln, Register-Links, Routen, Klick-Aktionen und Tasten aus der Registry; Panels folgen jeder Route
- [x] Eingeschaltete Bausteine aus `/api/studyhub` (`features`); ausgeschaltete verschwinden ohne Neuladen, ohne Server sind alle sichtbar
- [x] Doppelte ID oder Aktion: Baustein wird nicht registriert (Konsole)
- [x] Ohne registrierten Baustein sieht StudyHub aus wie vorher (im Browser mit einem Probe-Baustein geprüft)
- [ ] Am Mac: StudyHub im App-Fenster und im Browser unverändert, Dark Mode

### H21 · Phase 1, PR 5: Chat als erster Baustein
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“ (Reihenfolge geändert: Chat vor Karteikarten)

- [x] `server/features/chat/` (Logik aus `server/chat.py`, Endpunkte `/api/chat` aus `app.py`), URLs unverändert
- [x] Daten über `ctx.data_dir`: `KI/chat.json` → `chat/chat.json` beim ersten Start (Konflikt: `.alt` daneben)
- [x] `ui/studyhub/features/chat.js` registriert Panel, Topbar-Knopf, Aktionen, Tour-Schritt; fester Knopf und Aufruf in `app.js` entfallen
- [x] Vertrag: `FeatureContext` (Context im Endpunkt), `adopt_legacy()` (Altdatei übernehmen)
- [x] Tests: Schreibgrenze, Migration, Konflikt, ausgeschaltet 404
- [x] Bis zum Katalog (PR 8) ab Werk an, damit nach dem Update nichts fehlt
- [ ] Am Mac: Chat-Verlauf nach dem Update noch da, Panel auf und zu, Dark Mode

### H22 · Phase 1, PR 6: Bibliotheken als Baustein
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“

- [x] `server/features/libraries/` (Logik aus `server/libraries.py`, Endpunkte `/api/libraries*` aus `app.py`, Messschleife als `start`, `/bib` als Telegram-Befehl des Bausteins), URLs unverändert
- [x] Daten über `ctx.data_dir`: `bibliothek.sqlite3` (+ `-wal`, `-shm`, `-journal`) → `libraries/`, `bib_alarm` → `features.libraries.alarm`
- [x] Migration hält einen laufenden launchd-Job vorher an und trägt ihn mit dem neuen Skriptpfad wieder ein; im Demo-Modus kein Eingriff in den echten Job
- [x] Ausschalten hält den Job an (`on_disable`, neu im Vertrag), Einschalten nimmt ihn wieder auf; Telegram-Befehle bekommen den Context
- [x] `ui/studyhub/features/libraries.js`: Seite und Aktionen über die Registry; feste Stellen in `app.js` entfallen
- [x] Bis zum Katalog (PR 8) ab Werk an
- [ ] Am Mac: Verlauf nach dem Update vollständig, Hintergrund-Messung läuft weiter (`launchctl print gui/$UID/local.ilias-lerner.bibliothek` zeigt `logic.py`), `/bib` antwortet

### H23 · Phase 1, PR 7: Katalog (Bausteine ein- und ausschalten)
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“

- [x] `GET /api/features`, `PATCH /api/features/<id>`, `POST /api/features/pack` (Startpakete „Nur Dateien“, „Lernen“ = alle Werkzeuge, „Alles“)
- [x] Einstellungen: Karte „Bausteine“ mit Schalter je Baustein (Art, Beschreibung, fehlende Fähigkeit); Wirkung ohne Neustart
- [x] Einrichtungsassistent: neuer Schritt „Umfang“ mit Startpaket
- [x] Chat und Bibliotheken ab Werk aus; Bestandsübernahme beim ersten Start: eingerichtete Installationen (Uni-ID) behalten, was vorher fester Teil war (`existed_before`), danach entscheidet nur der Schalter
- [ ] Am Mac: nach dem Update sind Chat und Bibliotheken weiter da; Ausschalten in den Einstellungen blendet Knopf bzw. Seite sofort aus, Einschalten holt sie zurück

### H24 · Phase 1, PR 8: Karteikarten als Baustein (Server)
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“, Entscheidung 16.12.: Karteikarten einzeln umziehen

- [x] `server/features/cards/` (Logik aus `server/cards.py`, Endpunkte `/api/cards/*` und `/api/anki/*` aus `app.py`), URLs unverändert
- [x] `karten.json` → `cards/karten.json` (einmalig beim ersten Start)
- [x] Stapel je Kurs über den Hook `overview` (Vertrag: bekommt jetzt `CourseView` mit Dateien und KI-Cache); Karte verweist auf die Datei, nicht auf die Themennummer
- [x] Übergang: `/api/studyhub` liefert `karten` im bisherigen Format, bis die Oberfläche umzieht (PR 9); ausgeschaltet leerer Stapel, keine Karten-Chips
- [x] Bestandsinstallationen behalten Karteikarten eingeschaltet (`existed_before`)
- [ ] Am Mac: nach dem Update Lernstand vollständig (fällige Karten wie vorher), Anki-Import/-Export geht

### H25 · Phase 1, PR 9: Karteikarten als Baustein (Oberfläche)
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“

- [x] `ui/studyhub/features/cards.js`: Tab und Kachel „Karteikarten“, Lernrunde mit Tasten, Anki und Textdateien; aus `app.js` und `live.js` entfernt
- [x] Neue Andockstelle `themaKnoepfe` (Tab „Zusammenfassung“: „Karten lernen/erstellen“, „Karten an Telegram“)
- [x] Server: Übergangsformat `detail["karten"]` entfällt; Bausteine liefern optional `info` (Kurskachel) und `heute` (Chips „Heute dran“), `studyhub.py` kennt keine Karten mehr
- [x] Ausgeschaltet: kein Tab, keine Kachel, keine Knöpfe, keine Chips; `#/modul/<id>/karteikarten` fällt auf „Übersicht“ zurück
- [ ] Am Mac: Lernrunde mit Tasten, Anki-Austausch, Aus- und Einschalten unter Einstellungen › Bausteine

### H26 · Phase 1, PR 10: Metadaten (Kursbibliothek)
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“

- [x] `core/library.py`: `library_dir()` als einzige Stelle für den Bibliotheksordner (heute `target_dir`); Abgleich, Finder-Anzeige, Projektpaket und ecoreps-Videos nutzen sie
- [x] `~/StudyHub` als erster Vorschlag im Assistenten (App und Terminal); bestehende Zielordner bleiben
- [x] `kursbibliothek.sqlite3`, Tabelle `files` (Pfad, Kurs, Quelle, Herkunft, Art, Größe, Hash, Zeiten, entfernt, einsortiert von), WAL für App und Hintergrund-Abgleich
- [x] Erstbefüllung beim ersten Start der App, danach nach jedem Abgleich und Upload; Kurs umbenennen zieht mit
- [ ] Am Mac: nach einem Abgleich `sqlite3 ~/Library/Application\ Support/ILIAS-Sync/kursbibliothek.sqlite3 "select source, count(*) from files group by source"` zeigt plausible Zahlen


### H32 · Phase 1, PR 11: Ereignisse
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“

- [x] `core/events.py`: dauerhafte Warteschlange (`events`, `cursors`) in `kursbibliothek.sqlite3`, WAL; neuer Abnehmer beginnt beim aktuellen Stand, `ack()` nur vorwärts, Aufräumen nach 30 Tagen
- [x] Meldungen: `library.scan()` → `datei.neu|geaendert|entfernt` (in derselben Transaktion, nicht bei der Erstbefüllung, nicht bei reiner Zeitänderung); Abgleich → `abgleich.fertig`, auch im Hintergrund-Job ohne App
- [x] Bausteinvertrag: `Feature.events = {"datei.neu": handler}`, unbekannte Arten brechen den Start ab; Zustellung nur an aktive Bausteine, Fehler im Handler werden protokolliert und blockieren nicht
- [x] Suchaufnahme reagiert auf Datei-Ereignisse sofort statt nach 10 Minuten
- [ ] Am Mac: Abgleich im Hintergrund bei geschlossener App, danach App öffnen: neue Dateien sind nach wenigen Sekunden in der Suche


### H33 · Phase 1, PR 12: Menüleiste und Nur-Ordner-Modus
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“

- [x] `menubar.py`: Symbol in der Menüleiste mit Statuszeile, „Jetzt abgleichen“, „Bibliotheksordner öffnen“, „StudyHub öffnen“, „Einstellungen …“, „Beenden“; Aktionen nur über die lokale API
- [x] Einstellung Darstellung › Oberfläche (`fenster` / `menueleiste`), `main.py --menueleiste`
- [x] `pyobjc-framework-cocoa` als direkte Abhängigkeit (nur macOS, Version wie bisher über pywebview)
- [ ] Am Mac: Oberfläche „Nur Menüleiste“, neu starten: kein Fenster und kein Dock-Symbol, Menüsymbol oben rechts, alle Einträge funktionieren; zweiter Start öffnet den Browser; zurück auf „Fenster“


### H34 · Phase 1, PR 13: Geführte Tour
**Branch:** `claude/project-thread-x5d4q2` · Plan: Phase 1 „Fundament“

- [x] `ui/studyhub/js/tour.js`: Hervorhebung mit Sprechblase, Weiter/Zurück/Beenden, Tasten Enter, ←, →, Esc; Hell und Dunkel
- [x] Schritte: Kern (Kurse, Suche, Abgleich, Einstellungen) plus `tour` der eingeschalteten Bausteine, nur sichtbare Ziele
- [x] Einmal automatisch nach der Einrichtung (`tour_gesehen` in `config.json`), sonst über Einstellungen › Über die App
- [ ] Am Mac: Tour im App-Fenster einmal durchklicken
- [x] Nachbesserung 19.12.: Knöpfe passen in die Sprechblase (Weiter ragte heraus), Knopf „?“ oben rechts und Eintrag in der Menüleiste starten die Tour jederzeit

### H27 · Lernseiten statt Plus-Knopf (offen, von Claude angelegt)
**Branch:** `claude/project-thread-u8s6vy` · Wunsch Michael 17.12.

- [x] Baustein `lernseiten`: Seiten je Kurs aus Blöcken (`abschnitt`, `text`, `formel`, `begriff`, `aufgabe`, `mindmap`, `liste`), je Seite ein Tab
- [x] Fester Katalog (Plus-Knopf mit Formelsammlung, Mindmap, Glossar, Übungsaufgaben), `course_skills.py` und `/api/studyhub/skills|skill-erstellen` entfernt; frühere Ergebnisse werden einmal als Lernseiten übernommen
- [x] MCP: `list_learning_pages`, `read_learning_page`, `save_learning_page`, `delete_learning_page`; Einweisung ergänzt
- [x] „+“ (zusammen mit „Bausteine in diesem Fach“) = Neue Lernseite aus freiem Wunsch (KI über alle Kursunterlagen); umbenennen, löschen
- [x] Aufgaben „Konnte ich“/„Nochmal“; offene unter „Heute dran“
- [x] Einrichtung: angemeldet → Start bei „Kurse“, Link „Einrichtung erneut durchlaufen“
- [ ] Am Mac: Claude Desktop legt eine Seite an, sie erscheint als Tab; „Seite erstellen“ mit Claude-Abo; frühere Skills sind als Seiten da

### H28 · Oberfläche nachbessern (Befunde 17.12.)
**Branch:** `claude/project-thread-v78gse`

- [x] GoodNotes als Ziel neben reMarkable: Original-PDF und Zusammenfassung „an GoodNotes“ im Thema; Einstellungen zeigen GoodNotes immer (mit Hinweis, wenn die Mac-App fehlt)
- [x] Hell/Dunkel manuell: Einstellungen › Darstellung (Wie macOS, Hell, Dunkel), gilt sofort und ab dem Start ohne Flackern
- [x] Lernplan-Kachel: gerade erledigter Eintrag bleibt 3 s sichtbar, verblasst und lässt sich mit einem Tipp zurück auf „offen“ setzen
- [x] Einstellungen: Status-Pillen mittig, Auswahlen brechen um statt über den Rand, Karten in Spalten ohne Lücken
- [x] Karteikarten löschen: einzelne Karte (zweistufig, ohne Dialog), ganzer Import je Herkunft; KI-Karten werden ausgeblendet
- [x] Eigene Downloads (Ordner oder ZIP) in einen Kurs importieren, Gliederung bleibt; Videos direkt in den Zielordner
- [ ] Am Mac: GoodNotes-Weitergabe, Darstellung nach Neustart, Import eines echten ecoreps-Downloads

### H29 · Claude-Artefakte je Kurs (Artefakte & Links)
**Branch:** `claude/project-thread-txgop4` · Wunsch Michael 18.12.

- [x] Baustein `artefakte` (Werkzeug, ab Werk aus): Verweise je Kurs in `APP_DIR/artefakte/links.json`, nur https, keine Duplikate je Kurs
- [x] Kachel „Artefakte & Links“ in der Kursübersicht; Klick öffnet die gespeicherte Adresse im Standardbrowser (`app_platform.open_url`)
- [x] Tab „+“: Titel und Link eintragen, zweistufig entfernen; Seite „Artefakte“ zeigt alle Kurse
- [x] MCP: `list_course_links`, `add_course_link`, `remove_course_link`; Einweisung ergänzt
- [ ] Am Mac: Baustein einschalten, GVWL-Artefakt per Claude Desktop einem Kurs zuordnen, Klick öffnet den Browser

### H30 · Kein Datenverlust bei parallelem Speichern
**Branch:** `claude/project-thread-x4z7b6`

Hintergrund-Abgleich (launchd), App und MCP schreiben dieselben JSON-Dateien. Bisher teilten sich alle Schreiber
die Zwischendatei `<name>.tmp`, und Lese-Ändere-Schreib-Vorgänge liefen ohne Sperre.

- [x] `core.save_json` schreibt über eine eigene, versteckte Zwischendatei je Vorgang und ersetzt atomar
- [x] Dateisperre `core.locked()` (flock über `app_platform.lock`, im Prozess wiederholt betretbar); `update_config`, `update_state`, `update_json` sperren
- [x] Server-Stellen mit Lesen-Ändern-Schreiben von `config.json`/`state.json` laufen gesperrt oder über `update_config`
- [x] Tests: parallele Threads und Prozesse verlieren keine Änderung, Leser sehen nie halbe Dateien
- [ ] Am Mac: App offen lassen, Abgleich läuft, währenddessen Einstellungen ändern

### H31 · Eingang mit KI-Sortierung und Bereich „Allgemein“
**Branch:** `claude/project-thread-4dv94g` · Wunsch Michael 18.12. (Entscheid: direkt einsortieren, Unsicheres wartet)

- [x] Baustein `eingang` (Werkzeug, ab Werk aus): Ziehen und Ablegen auf Startseite, Kursliste und Seite „Eingang“, dazu nativer Dialog für Dateien und Ordner
- [x] KI wählt Kurs oder „Allgemein“ und Kategorie (Skript, Übung, Altklausur, Lösung, Lernstrategie, Formelsammlung, Sonstiges), bis 8 Dateien je Anfrage, Claude mit Haiku
- [x] Eindeutiges sofort nach `<Kurs>/Eigene Dateien/<Kategorie>/`, Unsicheres wartet mit Vorschlag; Rückgängig, Verwerfen, von Hand ablegen
- [x] Ordner/ZIP über `uploads.import_tree` (Gliederung bleibt, KI wählt nur den Kurs)
- [x] „Allgemein“ als Kursordner im Spiegel; Lernstrategien bekommen einmalig einen Verweis im Lernprofil
- [x] Andockstelle `ablage` in `js/features.js` (Ziehen und Ablegen außerhalb eines Kurses)
- [ ] Am Mac: Baustein einschalten, eine Altklausur und ein Strategie-PDF auf die Startseite ziehen, Einsortierung und Rückgängig prüfen

### H35 · Ablegefeld und Eingangsordner
**Branch:** `claude/project-thread-4dv94g` · Wunsch Michael 19.12.

- [x] Beim Ziehen einer Datei erscheint ein großes Feld „Hier ablegen“ mit Ziel (Kurs bzw. Eingang); Eingang nimmt Dateien auf allen Seiten außer Kursseiten und Einrichtung an
- [x] Eingangsordner `<Zielordner>/Eingang`: neue, fertig geladene Dateien übernimmt die laufende App alle 5 s in den Eingang (danach aus dem Ordner entfernt), die KI sortiert wie gehabt
- [x] Halbe Downloads (`.crdownload`, `.part`, `.download` …), versteckte Dateien und Unterordner bleiben liegen; nicht erlaubte Typen einmal protokolliert
- [x] Seite „Eingang“ zeigt den Ordner mit „Im Finder öffnen“; `eingang.json` über `core.locked`
- [ ] Am Mac: Browser-Download in den Eingangsordner, Datei aus dem Finder hineinziehen, Ablegefeld hell und dunkel ansehen

### H36 · Tab „Dokumente“: Knöpfe oben rechts, Gruppen einklappbar
**Branch:** `claude/project-thread-x5d4q2` · Wunsch Michael 19.12.

- [x] „Eigene Dateien“, „Projektpaket für Claude“ und „Im Finder“ kompakt oben rechts neben dem Filter; die Zeilen darunter entfallen, offizielle Unterlagen rücken nach oben
- [x] Jede Dokumentgruppe (z. B. Lectures, Exercises) und die Lernplan-Karte lassen sich ein- und ausklappen; eingeklappt zeigt der Lernplan eine Zeile mit Stand
- [x] Zustand bleibt je Kurs gespeichert, auch nach App-Neustart: `config.json` → `zugeklappt` (PATCH `/api/settings`), weil das App-Fenster bei jedem Start einen neuen Port und privaten Modus hat und `localStorage` verliert (PR #55)
- [ ] Am Mac: Tab Dokumente hell und dunkel ansehen, Gruppe einklappen, App neu starten

### H37 · Dokumente: Ordnerebene, Kategorie ändern, kompakter Kopf
**Branch:** `claude/project-thread-3dpkjt` · Wunsch Michael 19.12.

- [x] Obere Ebene „Offizielle Unterlagen (ILIAS)“ und „Eigene Dateien“, beide einklappbar (Zustand je Kurs in `config.json` → `zugeklappt`, Schlüssel `<Kurs>|quelle-offiziell|eigen`); darunter die bisherigen Gruppen, bei eigenen Dateien als Kategorie
- [x] Neue Kategorie „Organisatorisches“ (erlaubte Taschenrechner, Anmeldung, Prüfungsordnung); `uploads.CATEGORIES` ist die gemeinsame Liste für Eingang und Tab
- [x] Falsch einsortiert: Auswahl je eigene Datei verschiebt sie (`PATCH /api/studyhub/kategorie`), Lernplan-Status und Ausblendung ziehen mit
- [x] Fortschritt oben rechts neben dem Kursnamen; große Lernplan-Karte im Tab entfällt (damit auch ihr Einklappen aus H36), Übersicht ohne doppelte Prozentzahl, engere Abstände
- [ ] Am Mac: Tab Dokumente und Übersicht hell und dunkel ansehen, Datei neu einsortieren

### H39 · Reader: Dokument im Vollbild mit „Teste mich zu Seite N“ (Stufe 1)
**Branch:** `claude/project-thread-eulqth` (aufbauend auf PR #56, H37) · Wunsch Michael 19.12.

- [x] Baustein `reader` (Werkzeug, ab Werk aus): ein Klick auf eine PDF im Tab „Dokumente“ oder in der Suche öffnet sie im App-Fenster im Vollbild (Esc schließt, „In Vorschau öffnen“ bleibt); ohne den Baustein öffnet wie bisher die Vorschau-App
- [x] Seitenleiste „Teste mich“: Seitenfeld „Ich bin auf Seite N“ (Pfeile oder Zahl, springt per `#page=N`), 4 Fragen zu den letzten drei Seiten bis N (Material: Seiten 1 bis N), Antworten tippen, Bewertung je Frage mit Musterantwort; zustandslos (`POST /api/reader/fragen`, `/api/reader/bewerten`)
- [x] Keine neue Abhängigkeit, keine automatische Seitenerkennung (PDF.js nur nach Freigabe, Stufe 2)
- [x] Fragen und Bewertung laufen bei Claude (Abo und API) mit Sonnet 5.5, andere Anbieter behalten ihr Modell
- [x] Pfeiltasten im Reader: → und ↓ eine Seite weiter, ← und ↑ zurück; Seitenfeld, Anzeige (`#page=N`) und Fragen springen gemeinsam (Fokus kehrt nach dem Laden der Anzeige an den Reader zurück)
- [ ] Am Mac prüfen: PDF erscheint im Rahmen des App-Fensters (WKWebView) und springt auf `#page=N`, Pfeiltasten blättern auch, wenn die PDF-Anzeige den Fokus hatte; Vollbild hin und zurück; hell und dunkel; Baustein im Katalog einschalten
- Noch nicht Teil von Stufe 1: „Passende Übung/Altklausuraufgabe zu Seite N“ (braucht Aufgabenindex und Aufgabenpool-Schema), GoodNotes-Rückweg

### H38 · „Von Claude einsortieren lassen“ für lose eigene Dateien
**Branch:** `claude/project-thread-3dpkjt` · Wunsch Michael 19.12.

- [x] Knopf über der Gruppe „Nicht einsortiert“ (Tab Dokumente, nur mit Baustein Eingang): holt alle losen Dateien unter `<Kurs>/Eigene Dateien/` in den Eingang (`POST /api/eingang/kurs`); der Kurs steht fest, die KI wählt nur die Kategorie
- [x] Ergebnis wie im Eingang: Eindeutiges liegt gleich in der Kategorie (Tab aktualisiert sich), Unsicheres wartet unter „Eingang“, Rückgängig dort; Lernplan-Status und Ausblendung ziehen mit
- [ ] Am Mac mit den FIMA-Dateien ausprobieren

### H40 · Reader 2: Verlauf, Wegklicken, Schwerpunkt, Altklausuraufgabe
**Branch:** `claude/project-thread-eulqth` · Wunsch Michael 19.12. (Phase A; Phase B = Fehlerliste, H41)

- [x] Jede Runde (Fragen oder Altklausuraufgabe) wird je Dokument gespeichert (`reader/verlauf.json`, `core.locked`); offene Fragen und Antwortentwürfe bleiben nach Schließen und Neustart, der Reader öffnet auf der Seite der letzten Runde
- [x] × wirft eine Runde weg (auch aus Versehen gestartete), ohne Rückfrage
- [x] Optionales Feld „Schwerpunkt“ (z. B. „vor allem Folie 6, Rechnen“) gilt für die nächste Runde
- [x] Knopf „Altklausuraufgabe“: Claude wählt aus den Altklausuren des Kurses mit Text (Pfad enthält klausur/exam/midterm, keine Lösungen) eine Aufgabe zum Stoff bis Seite N; Bewertung wie bei den Fragen
- [x] Statusleiste: „2 Fragen offen · 5 von 8 richtig“ im Reader-Kopf und als Hinweis je Datei im Tab „Dokumente“ (`features.reader.stand` aus `overview`)
- [x] API: `GET /api/reader/verlauf`, `POST /fragen`, `/altklausur`, `/bewerten` (jetzt über die gespeicherte Runde), `PATCH /runde` (Entwurf), `DELETE /runde`
- [ ] Am Mac: Reader schließen, App neu starten, Fragen wieder da? Altklausuraufgabe mit einer Altklausur mit Text; Statushinweis im Tab Dokumente (aktualisiert sich nach dem nächsten Abgleich)
- [x] Viele Altklausuren (GVWL: 25): Der Server sucht die Klausurseiten heraus, die zum Stoff passen, statt von jeder den Anfang zu schicken (das waren nur Deckblätter); ohne passende Aufgabe kommt eine Meldung statt einer gespeicherten Runde
- Grenzen: gescannte Altklausuren gehen nicht; ohne Aufgabenindex passt die Aufgabe nur ungefähr

### H41 · Reader 3: Fehlerliste, Fehler wiederholen, MCP, Halt auf der letzten Seite
**Branch:** `claude/project-thread-eulqth` · Wunsch Michael 19.12. (Phase B)

- [x] Falsche und teilweise richtige Antworten kommen nach der Bewertung in die Fehlerliste (`reader/fehler.json`, je Frage Seite, letzte Antwort, Rückmeldung, Musterantwort, Zähler); „offen“ (leer) zählt nicht
- [x] Knopf „Fehler wiederholen (N)“ stellt die offenen Fehler des Dokuments neu (am wenigsten geübt zuerst, bis zu 4, ohne KI-Aufruf für die Fragen); zweimal in Folge richtig = erledigt, eine falsche Wiederholung setzt die Serie zurück
- [x] Fehlerliste im Reader (offene zuerst, Musterantwort aufklappbar, × entfernt einen Eintrag); Wegklicken einer Runde lässt die Liste unberührt
- [x] Statusleiste zeigt „3 Fehler offen“, auch als Hinweis je Datei im Tab „Dokumente“
- [x] MCP `read_study_mistakes(course, only_open)`: Claude liest die Fehlerliste eines Kurses und übt gezielt
- [x] Blättern hält auf der letzten Seite (Seitenzahl über pypdf im Verlauf; Fund des Mac-Tests, dort schon korrigiert)
- [x] Entwürfe werden schon beim Tippen gesichert (⌘Q mitten in der Antwort); eine späte KI-Antwort landet nicht im inzwischen geöffneten anderen Dokument
- [ ] Am Mac: absichtlich falsch antworten, Fehler wiederholen, zweimal richtig; Fehlerliste nach App-Neustart; in Claude Desktop `read_study_mistakes` aufrufen

### H44 · Passende Übung im Reader

- [x] Der Reader findet zu Seite und Schwerpunkt eine nummerierte Originalaufgabe aus Übungsunterlagen des Kurses.
- [x] Die Runde nennt Datei und Seite. Altklausuren und Lösungsdateien bleiben bei der Übungsauswahl außen vor.
- [x] Fehlen passende Textaufgaben, zeigt der Reader eine Meldung und speichert keine Runde.

### H42 · Neue Dateien direkt aus „Heute dran“ öffnen

- [x] Der Hinweis auf neue Dateien öffnet den jeweiligen Kurs mit aktivem Filter „Neu“.
- [x] „Alles“ zeigt die ungekürzte Dokumentliste wieder an.

### H43 · Build-Kennung in der App

- [x] Über die App zeigt eine vom installierten Code abgeleitete Kennung neben der Versionsnummer.
- [x] Die Kennung funktioniert auch in einer Installation ohne Git.

### H47 · Probeklausur entkoppelt Auswertung und Entwürfe

- [x] Eine laufende KI-Auswertung blockiert Start und Entwürfe anderer Kurse nicht.
- [x] Eingaben werden gebündelt gespeichert. Der Timer nutzt die Serverzeit als Ausgangspunkt.
- [x] Falsche und teilweise richtige Klausurantworten erscheinen beim Quelldokument in der Fehlerliste.
- [x] Mehrfachauswahl und Umbenennen während der Auswertung getestet.

### H45 · Zeitgesteuerte Probeklausur pro Kurs

- [x] Kurs-Tab „Probeklausur“ bei aktivem Reader. Bis zu drei Originalaufgaben aus lesbaren Übungsblättern und Altklausuren.
- [x] Bearbeitungszeit wählbar. Antworten bleiben nach einem Neustart erhalten, die Frist läuft weiter.
- [x] Bei Abgabe oder Zeitablauf werden die gesicherten Antworten ausgewertet. Feedback und Quellen erscheinen danach.

### H46 · Aufgabenpool erkennt nummerierte Arbeitsaufträge

- [x] Nummern wie „1.“, „2)“ und „3.1“ sowie englische Aufgabenüberschriften werden erkannt.
- [x] Reine Agenda- und Inhaltsverzeichniszeilen erscheinen nicht als Aufgaben.

### H48 · Belegtes Klausurlayout aus dem KI-Client

- [x] Kursbezogene Vorlage mit Belegen, Revision, Zeit, Punkten und Aufgabenformaten über MCP oder JSON übernehmen.
- [x] Einen passenden extern erstellten Entwurf in StudyHub nativ bearbeiten, einschließlich Multiple Choice.
- [x] Neue Versuche verwenden die aktuelle Vorlage. Laufende Versuche behalten Zeit und Punkte.

### H49 · Modulseite: Kopfband statt Übersicht, kompakte Dokumente-Zeile
**Branch:** `claude/project-thread-0gh2hc` · Wunsch Michael 19.12.

- [x] Der Tab „Übersicht“ entfällt. Ein Kurs öffnet im Tab „Dokumente“; alte Links auf `/uebersicht` landen dort.
- [x] Das Kopfband zeigt Fortschritt, „Weiterlernen“ (nächste offene Datei) und Hinweise der Bausteine (fällige Karten, Artefakte).
- [x] Baustein-Andockstelle `widgets` wird zu `kopfChips`.
- [x] Im Tab „Dokumente“ stehen Zählung, Filter und Symbolknöpfe (Eigene Dateien, Projektpaket, Finder) in einer Zeile.

### H53 · Probeklausur: Zurück zur Übersicht, Werkzeuge unter „Erweitert“
**Branch:** `claude/project-thread-frbh1h` · Wunsch Michael 19.12.

- [x] Eine geladene Probeklausur lässt sich oben über „← Übersicht“ verlassen, auch nach der Abgabe. Die Zeit läuft weiter, Antworten bleiben gespeichert.
- [x] Die Übersicht führt zur laufenden Probeklausur zurück („Fortsetzen“) oder zeigt das letzte Ergebnis.
- [x] „Vorlage neu laden“, Layout/Entwurf ex- und importieren stehen unter „Erweitert“, jeweils mit Erklärsatz.

### H50 · Dokumente nach Art gliedern, Weiterlernen sinnvoller
**Branch:** `claude/project-thread-0gh2hc` · Wunsch Michael 19.12.

- [x] `server/ordnung.py` ordnet jede Kursdatei einer Art zu (Vorlesung, Übung, Altklausur, Organisatorisches, …), allein aus Pfad und Dateiname, für alle Kurse gleich. Nichts wird verschoben.
- [x] Der Tab „Dokumente“ zeigt Kacheln je Art mit Anzahl, Stand und Neuem; die Liste folgt nach dem Klick. „Offiziell/Eigene“ entfällt als oberste Ebene, eigene Dateien tragen die Marke „eigen“.
- [x] Vorlesungen und Übungen sind nach Nummer, Altklausuren nach Jahr und Termin sortiert; Lösungen stehen hinter ihrem Blatt bzw. ihrer Klausur und tragen die Marke „Lösung“.
- [x] „Weiterlernen“ schlägt zuerst Vorlesungen und Übungen aus ILIAS vor und lässt sich mit × überspringen.

### H51 · Dokumente: Mehrfachauswahl und gemeinsames Zuordnen
**Branch:** `claude/project-thread-0gh2hc` · Wunsch Michael 19.12.

- [x] Im Tab „Dokumente“ lassen sich Dateien markieren („Auswählen“): einzeln, als Bereich mit Shift-Klick, je Gruppe oder alle in der Ansicht. Das Auswahlfeld (rund, blau) ist vom Erledigt-Haken (eckig, grün) getrennt.
- [x] Die Auswahl wird gemeinsam einer Art zugeordnet (`PATCH /api/studyhub/rubrik`, bis 1000 Pfade). Das gilt nur in der Anzeige und für ILIAS-Dateien ebenso; „Automatisch“ nimmt die Wahl zurück. Die Wahl zieht bei Umbenennen und Einsortieren mit.
- [x] Der Erledigt-Haken ist mittig (Browser-Standard-Innenabstand des Buttons entfernt).

### H54 · Probeklausur-Übersicht mit Kacheln
**Branch:** `claude/probeklausur-kacheln-h52` · Wunsch Michael 19.12.

- [x] Jeder gespeicherte Entwurf eines Kurses ist eine eigene Probeklausur (`save_exam_draft` überschreibt nicht mehr, bis 30, Duplikate nur einmal).
- [x] Kachel je Probeklausur: Aufgabenzahl, Fortschritt der laufenden Klausur, bestes und letztes Ergebnis in Prozent, Anzahl Versuche.
- [x] Knopf je Kachel: „Starten“, „Fortsetzen“ oder „Nochmal“; gesperrt, solange eine andere läuft oder der Entwurf nicht zum Layout passt.
- [x] Ergebnisse je Versuch bleiben im Verlauf (`reader/probeklausur-verlauf.json`).

### H55 · ecoreps: „Alle abgleichen“ und Hinweis nach der Anmeldung
**Branch:** `claude/project-thread-2o1u2u` · Wunsch Michael 20.12. („ich sehe nur FIMA“)

- [x] Knopf „Alle abgleichen“ in Einstellungen › ecoreps (ab zwei Kursen): alle zugeordneten Kurse nacheinander, Anzeige „Kurs n von m“, „Anhalten“ beendet den ganzen Lauf.
- [x] Fehler eines Kurses stoppen die übrigen nicht und stehen im Ergebnis; abgelaufene Anmeldung beendet den Lauf mit Hinweis zum Neu-Anmelden.
- [x] Nach der Anmeldung erklärt ein Hinweis, dass StudyHub nichts automatisch lädt und Kurse von Hand hinzugefügt werden.
- [x] Fehlerbild F41, KI-Einweisung ergänzt.

### H56 · ecoreps: Kurse aus dem Konto übernehmen, Anmelden ohne Kurs
**Branch:** `claude/project-thread-2o1u2u` · Wunsch Michael 20.12. („kannst du das nicht ändern?“), Schnittstelle per Mac-Probe 20.12. geprüft

- [x] Anmelden geht ohne eingetragenen Kurs.
- [x] Nach der Anmeldung und per „Kurse suchen“ liest StudyHub die Kurse des Kontos (`/v2/profile/courses`, nur `active`).
- [x] Noch nicht zugeordnete Kurse stehen mit vorgeschlagenem Kursordner (passender ILIAS-Kurs, sonst Titel) und „Übernehmen“ in der Karte; abgelaufene mit Hinweis „bei ecoreps reaktivieren“.
- [x] Scheitert die Kursliste, bleibt die Anmeldung gültig.

### H57 · ecoreps: Eingaben während eines Abgleichs, gesperrte Kapitel, Bremse
**Branch:** `claude/project-thread-2o1u2u` · Befund Michael 20.12.

- [x] Während eines laufenden Abgleichs lassen sich Kursadresse und Kursordner eintippen und aus der Vorschlagsliste wählen (kein Neuzeichnen bei Fokus im Textfeld).
- [x] Getippte Werte bleiben nach dem Neuzeichnen stehen; der Fortschritt läuft weiter, sobald das Feld verlassen wird.
- [x] Gesperrtes Kapitel (HTTP 403) wird übersprungen statt den Kurs als „Anmeldung abgelaufen“ abzubrechen; erst 15 hintereinander gelten als Anmeldeproblem. 401 bleibt Anmeldung.
- [x] HTTP 429: warten (Retry-After, sonst 5/15/30/60 s) und erneut versuchen.
- [x] Kurse, die ecoreps als nicht gekauft meldet, lassen sich mit Hinweis übernehmen (QM lud trotzdem).
- [x] Abgelaufene Anmeldung steht im Protokoll.

### H58 · ecoreps-Videos in kleinerer Qualität
**Branch:** `claude/project-thread-2o1u2u` · Wunsch Michael 20.12. („brauche nicht Videos in Full HD“)

- [x] Einstellung „Videoqualität“ (360p, 540p, 720p, beste), Standard 540p; yt-dlp wählt höchstens diese Bildhöhe, sonst das kleinste Format.
- [x] Gilt für neu geladene Videos; Schalter in der ecoreps-Karte, sobald „Videos herunterladen“ an ist.
- [x] Fehlt die Stufe (manche Videos ohne 540p), beste bis zur nächsthöheren Stufe statt einer kleineren.
- [x] HTTP 429: längere Wartezeiten (10/30/60/120 s) und danach dauerhaft langsamer (Pause bis 2 s), weil am Mac nach ~50 s Abgleich trotz Wiederholung Kapitel fehlten.

### H59 · ecoreps: langsamer abrufen, bei Sperre selbst pausieren
**Branch:** `claude/project-thread-2o1u2u` · Wunsch Michael 20.12. nach über einstündiger Sperre (Protokoll-Auswertung am Mac)

- [x] Grundtempo 3,5 s je Abruf (~17/min) statt 0,15 s.
- [x] HTTP 429: 1 min, 15 min, dann je 1 h Pause (höchstens 6) am selben Kapitel, Hinweis „Pause bis HH:MM“ in der Karte; „Anhalten“ beendet auch die Pause.
- [x] Hält die Sperre an, endet der Lauf mit gespeichertem Stand („ecoreps sperrt weiter“), auch bei „Alle abgleichen“ (keine weiteren Kurse).
- [x] Verbindungsfehler (ETIMEDOUT) einmal nach 15 s wiederholt.

### H60 · Klausurmodus und Sofortfeedback

- [x] Vor dem Start zwischen zeitgesteuerter Klausur und Übung mit Sofortfeedback wählen.
- [x] Im Übungsmodus zeigt „Antwort prüfen“ den Lösungsweg nur zur gerade beantworteten Aufgabe.
- [x] Bei Klausuren erscheinen Rückmeldung und Fehlerlisteneinträge erst nach Abgabe. Beide Modi sind über den MCP-Fehlerpool abfragbar.

### H61 · Originalklausuren und eigene Fehler üben

- [x] Originalklausuren per MCP oder JSON mit PDF-Seiten und belegten Lösungsschlüsseln hinterlegen.
- [x] Eine gewählte Altklausur in Originalreihenfolge öffnen und ihre PDF-Seiten neben den Aufgaben ansehen.
- [x] Sofortfeedback anhand belegter Schlüssel. Fehlende Schlüssel bleiben unbewertet.
- [x] „Meine Fehler üben“ übernimmt falsche und teilweise richtige Antworten des letzten Ergebnisses in eine neue Übungsrunde.

### H60 · ecoreps: abgelaufener Kurs ist kein Anmeldefehler
**Branch:** `claude/project-thread-2o1u2u` · Befund Mac 21.12. (QM und VWL: 5 Vorschau-Kapitel, dann 403)

- [x] 15 gesperrte Kapitel hintereinander → Meldung „Zugang zum Kurs bei ecoreps abgelaufen … Kurs reaktivieren“ statt „nicht angemeldet“; Anmeldestand bleibt.
- [x] „Alle abgleichen“ macht danach mit dem nächsten Kurs weiter.
- [x] Kursliste: nicht gekaufte Kurse mit Hinweis „nur Vorschau-Kapitel, erst reaktivieren“.
- [x] Nachtrag H59: „Anhalten“ greift auch in den 1- und 15-Minuten-Wartezeiten bei HTTP 429 (vorher nur in der einstündigen Pause).
- [x] HTTP 401: Zugangstoken einmal neu von der Kursseite lesen, erst dann „Anmeldung abgelaufen“ (Token kann in langen Läufen ablaufen, Sitzung gilt weiter; Gültigkeitsdauer ungeprüft).

### H67 · Probeklausur-Kacheln umbenennen und entfernen
**Branch:** `claude/probeklausur-verwalten-h67` · Wunsch Michael 19.12.

- [x] Jede Kachel hat unter „Verwalten“ ein Namensfeld und „Entfernen“ (zweistufig, ein laufender Versuch bleibt erhalten).
- [x] API `PATCH`/`DELETE /api/reader/klausurentwurf?kurs&id`; unbekannte Entwürfe liefern 404.

### H12 · Gemini als vierter KI-Anbieter
**Verantwortlich:** B

- [x] `_gemini_doc()` in `server/ai.py` mit derselben Rückgabe wie `_claude()` (`output, meta`), gescannte PDFs als PDF
- [x] Google-AI-API-Key aus dem Schlüsselbund (derselbe wie für Gemma über die Gemini API), keine neue Abhängigkeit
- [x] Anbieter in `/api/ai/providers`, Einstellungen (StudyHub, klassisch), Einrichtungs-Assistent und als Tutor-Gehirn
- [x] Tests mit ersetzter API (kein echter Aufruf)
- [x] Am Mac mit echtem Key geprüft

### V3 · ecoreps als Quelle: saubere PDFs, klickbare Videos
**Branch:** `claude/project-thread-y27g71` · Plan: Gesamtvision Phase 3, Doc „ecoreps-Quelle: Plan“

Die Kapitel-API liefert den Text nur als gerenderte LaTeX-Bilder (ein Bild je Abschnitt), Videos als Vimeo-IDs mit Länge.
Kapitel-PDFs entstehen aus diesen Bildern mit eigener Vorlage, Videokarten an ihrer Stelle, ohne Seitenreste.

- [x] A: Datenmodell, Parser für Kurs- und Kapitelantwort, HTML-Druckvorlage mit Videokarten, Ablage (`server/ecoreps/`), Tests mit künstlichen Daten
- [x] A: Abschnittstyp `AdminsOnly` an echten Aufgaben-Kapiteln geprüft: Aufgabenstellung
- [x] B: PDF aus der Vorlage, QR-Codes, Login und Abruf, Einstellungen und Oberfläche (Playwright, segno: freigegeben 16.12.)
- [ ] B: am Mac mit echtem Login geprüft (Anmeldefenster, Abgleich eines Kurses, PDFs im Zielordner)
- [ ] B: drei echte Kapitel (Zusammenfassung, Aufgabe, Altklausur) neben dem alten PDF verglichen
- [x] C: Abschrift je Bild mit Claude (Abo, Schalter „Abschrift durch Claude“, Standard aus) → Markdown mit LaTeX und unsichtbare Textebene im PDF
- [ ] C: am Mac 20 Bilder stichprobenartig gegen die Abschrift geprüft (auch WebP-Bilder der Altklausuren)
- [x] D: Video-Download (yt-dlp, imageio-ffmpeg: freigegeben 16.12.) direkt in den Zielordner unter `<Kurs>/ecoreps/Videos/`, nie an Tablets; Videokarte verlinkt das lokale Video über `studyhub://video/…` (offline; Vorschau öffnet keine `file:`-Links), QR-Code auf ecoreps; Bereiche einzeln abwählbar, Platzschutz 5 GB
- [ ] D: am Mac ein Kurs vollständig geladen (Bild und Ton zusammengeführt), zweiter Lauf überspringt alles
- [x] Kursseite: `<Kurs>/ecoreps/Kursseite.html` mit Gliederung, Suche, Lösungen und Abschrift aufklappbar, Videos aufklappbar auf der Seite (offline, nie im Spiegel)
- [x] Videokarte im PDF über den Linkdienst `http://127.0.0.1:47123/…` (Vorschau öffnet weder `file:` noch `studyhub://`); Einstellung „Videokarte im PDF öffnet“: Kursseite, StudyHub oder nur Video
- [x] E (Teil 1): Baustein „ecoreps“ mit Kurs-Tab, der die Kursseite zeigt (Katalog-Schalter, Bestand behält ihn an)
- [ ] Kursseite und Linkdienst am Mac geprüft (Klick in Vorschau öffnet Kursseite bzw. StudyHub-Tab, Video spielt und spult)
- [x] ecoreps im Fach: Kachel und Videoliste (QuickTime), „Im Browser öffnen“ ohne laufendes StudyHub, Bausteine je Fach ausblendbar, Umbenennen des Kurses zieht die Zuordnung mit
- [x] Anmeldefenster mit Chrome-Sandbox (kein `--no-sandbox`), geht selbst zur Anmeldeseite, neuer Versuch bei hängender Verbindung
- [x] Vollbild im Tab „ecoreps“: nur der Kurs, App-Fenster im macOS-Vollbild, Esc beendet
- [x] Kursseite: Kapitel abhaken, Fortschrittsleiste, Themen einklappbar; der Stand bleibt gespeichert
- [x] Kursseite nutzt die volle Breite, im Tab und im Vollbild
- [x] Kursseite: Weiter und Zurück je Kapitel, Tasten N, P und E
- [x] Anmeldefenster kommt nach vorn (lag hinter StudyHub); „Fenster zeigen“, solange die Anmeldung läuft
- [x] Chrome läuft auf Apple-Chips nativ statt unter Rosetta; die Anmeldeseite blieb sonst minutenlang weiß
- [x] ecoreps-Paket: „Paket sichern“ (ZIP ohne Kompression mit Rohdaten, PDFs, Original-Videos, Manifest mit SHA-256; Positivliste, nie Browserprofil, Cookies oder Schlüssel) und „Paket einlesen“ auf einem zweiten Mac (prüft Hashes, überschreibt nichts, führt Index und Lernstand zusammen, Kursseite neu); `server/ecoreps/takeout.py`
- [x] Zuordnung Vorlesung ↔ ecoreps-Kapitel („Dazu passt ecoreps 04 …“ unter der Datei im Tab Dokumente): von Hand oder per KI-Vorschlag (nur nach Klick gespeichert), Schlüssel Inhaltshash, reist im Paket mit; neue Andockstelle `dateiHinweise`; `server/ecoreps/zuordnung.py`
- [ ] Am Mac: Zuordnung im echten Kurs ausprobieren (Auswahl, KI-Vorschlag, „Im Kurs öffnen“)
- [ ] Am Mac: Paket sichern und auf einem zweiten Rechner einlesen (echte Videos, Zip64 über 4 GB)
- [ ] Am Mac: einmal mit echtem Konto über das neue Fenster anmelden
- [ ] E (Teil 2): Abgleich, Anmeldung und Einstellungen aus `app.py` in den Baustein umziehen

### H9 · Tests und Qualität (laufend)
**Verantwortlich:** alle

- [ ] CI bleibt auf jedem PR grün.
- [ ] Jeder behobene Fehler bekommt einen Test.

---

## Weitergabe an andere (W1–W5)

Ziel: Andere Studierende (Mac) können die App ohne Entwicklerwerkzeuge installieren, aktualisieren und entfernen.

### W1 · Installation, Update, Deinstallation
- [x] `scripts/install.sh`: ohne Admin-Rechte, Xcode und git; Programm an fester Stelle, App in `~/Applications`
- [x] Update über denselben Befehl, Daten und Python-Umgebung bleiben; Hintergrund-Jobs ziehen beim App-Start nach
- [x] `scripts/uninstall.sh`, mit `--alles` auch Daten und Schlüsselbund (nicht, wenn die Terminal-Version sie nutzt)
- [x] App-Symbol fertig im Repo (`assets/AppIcon.icns`), Version in Einstellungen › Über die App
- [x] Am Mac geprüft: Installation, Update, Deinstallation, Hintergrund-Jobs nach dem Update
- [ ] Installation per DMG ohne Terminal (`scripts/make_dmg.sh`, unsigniert, Gatekeeper-Hinweis); am Mac geprüft

### W2 · Texte und Zustände für App-Nutzer
- [x] Meldungen ohne Verweis auf das Terminal-Programm (`core/sync.py`, Notion-Zeile nur wenn eingerichtet)
- [x] Keine Beispieldaten im echten Modus (auch nicht bei Verbindungsfehlern): „Lädt …“ bzw. Fehlerseite mit „Erneut versuchen“
- [x] Knopf „Synchronisieren“ in StudyHub startet den Abgleich (warf vorher einen JS-Fehler)
- [x] Ollama ohne Homebrew einrichtbar (Hinweis auf ollama.com/download)
- [x] Fortschritt beim Abgleich („3 von 8 Kursen fertig · 1:20“), auch für einen schon laufenden Hintergrund-Abgleich

### W3 · KI-Einrichtung, Datenschutz, Kosten
- [x] Einrichtungsschritt „KI“ mit Hinweis, wohin Kursmaterial geht (StudyHub, klassischer Assistent)
- [x] Kosten pro Ergebnis und Monat anzeigen (Schätzung nach Listenpreisen, `PRICES` in `server/ai.py`)
- [x] Abgeschnittene JSON-Antworten als verständlicher Fehler statt HTTP 500

### W4 · CI
- [x] Linux-Job statt macOS-Job (bekam nie einen Runner), Spotlight-Suche (`mdfind`) in allen Tests ersetzt

### W5 · Doku, Lizenz, Release
- [x] Nutzeranleitung (`docs/anleitung.md`: Installation, Datenschutz, Kosten, FAQ, Deinstallation)
- [x] `LICENSE` (Alle Rechte vorbehalten), `THIRD_PARTY_NOTICES.md` (Test prüft gegen `uv.lock`)
- [x] Version 1.0.0
- [x] Release `v1.0.0` (Tag und ZIP), nach dem Fix „Einstellungen gehen beim Abgleich verloren“; am Mac aus dem ZIP installiert
- [ ] Installationsbefehl ohne Download des Projekts (erst, wenn das Repository öffentlich ist)

### A · Analyse vom 30.10.2026
- [x] A1 Fehler: Kurs umbenennen behält Lernstand und KI-Ergebnisse, Zielordner geprüft, Skills gespeichert,
  Cache der Oberfläche, Python 3.13–3.14
- [x] A2 StudyHub einzige Oberfläche: Suche (Dateinamen und Text), Frage zum Dokument, Weitergeben an
  Telegram/reMarkable, Im Finder zeigen; klassische Ansicht entfernt (Version 1.2.0)
- [x] A3 Anleitung „Was StudyHub kann“ (Lernplan, Karteikarten, Tutor, Bibliotheken, Suche, Weitergeben …)
- [ ] Später: „Heute dran“ nach Klausurtermin, Probeklausur für echte Kurse, Formeln (KaTeX, neue Abhängigkeit),
  Erinnerung an fällige Karten per Telegram, Zusammenfassung als PDF, Frage zu Dokumenten ohne Lernthema

---

## Nach dem Hackathon (ursprüngliche Roadmap)

Diese Ziele bleiben gültig, sind für heute aber bewusst zurückgestellt:

1. **Struktur:** Umzug nach `src/app_core`, `src/app_ui`, `src/app_platform` usw.;
   OS-spezifischer Code nur in `app_platform`.
2. **Windows-Version:** Aufgabenplanung statt launchd, Windows-Anmeldeinformationsverwaltung,
   Ersatz für osascript/GoodNotes; CI wieder auf macOS und Windows.
3. **Konfiguration:** `config.toml` und SQLite über `platformdirs`, `APP_DATA_DIR` statt `ILIAS_SYNC_HOME`.
4. **MCP-Server** (`app-mcp`, stdio) mit Lese-Tools und genau einem Schreib-Tool `save_summary`,
   Anbindung an Claude Desktop.
5. **Paketierung:** Installationsskripte bzw. signierte App, Deinstallation ohne Rückstände.
6. **Optional:** Betrieb auf Heimserver mit Tunnel und OAuth für claude.ai Web/Mobile.

### H63 · ILIAS während einer VPN-Beschränkung

- [x] VPN-Hinweis vor Anmeldung erkennen, lokale Dateien und Anmeldedaten bei erkannter Sperre behalten.
- [x] Automatischen Wiederanlauf und zeitlich begrenzten Hinweis auf der Startseite sowie Startguide ergänzen.
- [x] Mit tatsächlich geschalteter Hinweisseite am Mac prüfen (Erkennung am 25.12.2026).
- [x] Offenen Zugang im Uni-VPN erkennen (HARICA-Zertifikat, Sitzungscookies), sonst bleibt der Abgleich pausiert.

### H64 · Lokale Lernwege und Startguide für Mitwirkende

- [x] Lerneinheiten mit geprüften Aufgabenrevisionen im Reader und über MCP bereitstellen.
- [x] „Heute lernen“ und gezielte Wiederholung bei geeignetem Aufgabenmaterial anzeigen.
- [x] Startguide, Claude-Vorlage und Onboarding aktualisieren.
- [x] Programmstand aus Git und Einstiegshilfe im Mac-Paket mitliefern.

### H62 · Eingeladenen das getestete Startpaket bereitstellen

- [x] Nur aktuelle main-Merges mit grüner Push-CI und bestehender Installer-Historie zulassen.
- [x] DMG und ZIP lokal prüfen und Sicherung sowie Abbruchfälle mit Testdaten prüfen.
- [ ] Google autorisieren, LaunchAgent aktivieren und echten Download samt Freigaben prüfen.

### H65 · Signierte Aktualisierungen in StudyHub
- [x] Versionsnummer aus der main-Historie, Änderungsnotiz und signierte ZIP-Prüfsumme veröffentlichen.
- [x] Startseitenhinweis, manuelle Suche und optionale Installation beim Start.
- [x] Bei Klausur oder Abgleich verschieben, bei Installationsfehler alten Programmordner zurückholen.
- [ ] Freigabe mit einem separat eingeladenen Konto prüfen.

### H66 · „Meine Fehler“ und Claude-Anbindung im Reader
- [x] Seite `#/fehler` „Meine Fehler“: Fehlerliste aller Kurse offen sichtbar, Sprung zur Seite, „Nochmal üben“ für genau diese Frage, „Mit Claude“, Eintrag entfernen, Erledigte ein-/ausblendbar.
- [x] Reader: Knopf „Mit Claude besprechen“ öffnet Claude Desktop (`claude://claude.ai/new?q=…`) mit Kurs, Dokument und Seite im Eingabefeld.
- [x] MCP `save_study_result`: Übung aus dem Claude-Chat erscheint als Runde „Mit Claude geübt“ im Reader-Verlauf und (falsch/teilweise) in „Meine Fehler“.
- [ ] Am Mac prüfen: Link öffnet Claude Desktop mit vorbefülltem Auftrag; Claude ruft `save_study_result` zuverlässig auf.


### H68 · PDF-Einstieg: aus einer PDF schnell übbare Aufgaben
**Branch:** `claude/project-thread-r1deyi` · Wunsch Michael 22.12.

- [x] Reader › „Aufgaben aus diesem PDF übernehmen“ › „Aufgaben übernehmen“: Aufgaben einer Altklausur oder eines Übungsblatts wörtlich in den Aufgabenpool, jede gegen den PDF-Text der Seite geprüft (nicht auffindbare werden verworfen und gezählt).
- [x] Lösungen nur mit wörtlichem Zitat auf der genannten Seite (Lösungs-PDF mit ähnlichem Namen im selben Ordner oder dieselbe PDF); sonst bleibt die Aufgabe unbewertet. Zitat aus der Aufgabe selbst zählt nicht.
- [x] „Übungsfragen aus Folien“: KI-Fragen mit Zitat-Beleg auf der Folie, abgelegt als Klausur der Art „entwurf“ (Herkunft „folie“), im Archiv als „KI-Übung, keine Klausur“ gekennzeichnet, nicht im Klausur-Radar.
- [x] Themen der übernommenen Aufgaben als „vorschlag“ (von „ki“), bevorzugt aus bereits vorhandenen Themen-IDs des Kurses.
- [ ] Am Mac mit echter KI und echten PDFs (Altklausur mit Lösungsblatt, Foliensatz Strategic and International Management) prüfen.


### H69 · Gemeinsamer Lernstand je Kurs und Thema
**Branch:** `claude/project-thread-ioshit` (gestapelt auf H68) · Wunsch Michael 22.12.

- [x] Bewertete Antworten aus der App („Teste mich“) und aus Claude (`save_study_result`, neu mit `thema`) landen in `lernereignisse.json`; Radar, „Heute lernen“ und Wiederholung sehen sie.
- [x] Normale Fragen aus dem Chat (`record_study_question`) werden getrennt als „gefragt“ geführt, nie als Beleg für Können.
- [x] Eine Themenliste je Kurs (Aufgabenpool); Claude bekommt sie mit `read_learning_state` und soll sie wiederverwenden. Aus dem Fragetext vermutete Zuordnungen sind markiert und korrigierbar.
- [x] Anzeige „Lernstand“ auf „Meine Fehler“, kurzes Markdown für Claude (auch in `read_course_context`).
- [x] Nachfragen neutral/positiv („neu nachgefragt“), nie Schwäche; Folgeschritt (Wunsch Michael 22.12.): Auffrischen nach 1, 3, 7, 21 Tagen, erneute Nachfrage beginnt von vorn, „Kann ich schon“, höchstens 3 Themen.
- [ ] Am Mac prüfen: ruft Claude Desktop `save_study_result`/`record_study_question` zuverlässig auf; Themenliste sinnvoll (~15)?


### H70 · Lernplan ab Klausurtermin (kursunabhängig, aus Lernstrategie)
**Branch:** `claude/project-thread-3tv9vj` · Wunsch Michael 22.12.

- [x] Engine `server/lernplan.py`: rechnet rückwärts vom Klausurtermin (Startwert 28 Tage Vorlauf, änderbar); Schritte, Anteile und Termin kommen aus einer Strategie, Startwert Stoff → Aufgaben → Altklausuren → Fehler.
- [x] Lernstrategie hochladen (Kurs oder „Allgemein“) → „Plan daraus erstellen“: nur Schritte mit wörtlichem Zitat aus dem Text, Status „Erfahrungsbericht“, nie „belegt“.
- [x] Neue Bausteine melden Schrittarten (`register_signal`) und Belege (`register_evidence`), ohne die Engine zu ändern; Reader macht es für Aufgaben, Altklausuren, Fehler.
- [x] Belegt/Erfahrungsbericht/vermutet/unbekannt je Angabe; ohne belegtes Format oder belegte Schwerpunkte übt der Plan breit.
- [x] Karte „Lernplan“ im Tab „Dokumente“ der Kurse (nur bei eingetragenem Termin mit Phasen).
- [ ] Am Mac prüfen: Lernstrategie ablegen → Plan erstellen mit echter KI; Strategic and International Management (06.02.).


### H71 · Altklausur-Import und Auffrischen nach dem Mac-Test nachbessern
**Branch:** `claude/altklausur-import-fixes` · Befunde aus dem Mac-Test zu H68 und H69 (22. bis 25.12.)

- [x] Lösungstabellen („1.1 C“, je Version eine Spalte) liest der Server ohne KI. Weichen die Versionen ab, zählt nur die Version im Dateinamen; ist sie unklar, bleibt die Aufgabe ohne Lösung.
- [x] Fall- und Einleitungstexte, die Seiten vor der Teilfrage stehen, werden gegen ihre eigene Seite geprüft und als Gruppe gespeichert. Vorher verwarf der Import solche Teilfragen.
- [x] `record_study_question` mit `repeat=sinnvoll`, aber ohne erkennbares Thema, fordert Claude zum erneuten Aufruf mit Thema auf. Vorher ging der Vorschlag zum Auffrischen still verloren.

### H72 · Uni-VPN automatisch verbinden
**Branch:** `core/vpn-automatisch` (baut auf H63 auf) · Wunsch Michael 26.12.

- [x] Bei erkannter Sperre verbindet der Abgleich den Uni-VPN über den Cisco Secure Client (Gruppe WebVPN-Split) und läuft weiter; ab Werk aus, Schalter unter Einstellungen › Uni-VPN.
- [x] Passwort nur aus dem Schlüsselbund (ILIAS-Passwort oder eigenes VPN-Passwort), nie in Protokoll, Argumenten oder Dateien.
- [x] Höchstens ein Passwortversuch je Verbindung; nach einer Ablehnung oder unbekannten Rückfrage schaltet sich die Automatik aus und nennt den Grund.
- [x] Knopf „Uni-VPN verbinden“ auf der Startseite, solange der Abgleich pausiert.
- [x] Am Mac mit dem echten Client geprüft (26.12.): verbinden über StudyHub bei zuvor offenem Cisco-Client, danach Abgleich.
- [ ] Automatik mit dem echten Client beobachten: Der Abgleich verbindet bei der nächsten Sperre selbst.

### H73 · Gemeinsamer Aufgabenpool
**Branch:** `claude/project-thread-vly4gf` · Wunsch Michael 26.12.

- [x] Kurs-Tab „Aufgabenpool“: Pool anlegen oder mit Kurscode beitreten, Aufgaben laden, nach Thema filtern und üben (noch nicht Geübtes zuerst).
- [x] Einzelne eigene Aufgaben teilen; Vergleich mit den Kursunterlagen hält fast wörtliche Originale zurück, importierte Altklausuren werden nie angeboten.
- [x] Pool-Dienst für Cloudflare mit Kurscode, Mengenbegrenzung, Entfernen eigener und Melden fremder Aufgaben; lokal geprüft.
- [x] Paketformat mit Versionsnummer, damit Fälle mit Unterfragen später dazukommen können.
- [x] Dienst bei Cloudflare eingerichtet, Adresse eingetragen (docs/aufgabenpool.md).
- [x] Neue eigene Aufgaben automatisch teilen; Schalter je Kurs, beim Beitritt sichtbar an.
- [ ] Datenschutzseite um den Pool ergänzen, bevor andere ihn nutzen.
- [ ] Am Mac mit zwei Installationen prüfen.

### H74 · Klausurtrainer: Fälle, Punkteschema, geprüfte Musterlösungen, Kursprofile
**Branch:** `claude/project-thread-o56u0f` · Wunsch Michael 26.12., Verfahren nach Julians MockExam-Tool

- [x] Aufgaben mit Falltext, Tabellen und Unterfragen mit eigenen Punkten; gleiche Struktur wie Gruppen importierter Altklausuren; ältere Layouts und Entwürfe laufen unverändert.
- [x] Punkteschema je Schritt mit Teilpunkten, Folgefehlern und vorgeschlagener Fehlerart; Grenzen und Summe rechnet der Server. Zahlenantworten ohne KI.
- [x] Musterlösungen werden beim Speichern nachgerechnet; unabhängige Zweitlösung auf Knopfdruck, Ergebnis auf der Kachel ohne Lösungen zu verraten.
- [x] Kursprofile als Daten für Accounting, VWL und Management plus allgemeines Verfahren für jeden anderen Kurs; kein Kursmaterial im Repo.
- [ ] Mit echter KI am Mac prüfen: Entwurf über Claude Desktop erstellen, prüfen, bearbeiten und Bewertung mit einer Korrektur aus Julians Tool vergleichen.
- [ ] Später: Themenwahl nach Punktverlust und Rotation aus den gespeicherten Punkten.


### H75 · Probeklausur auf Papier und iPad mit eigenem Klausurfenster
**Branch:** `claude/project-thread-o56u0f` · Wunsch Michael 27.12., Ablauf nach Julians MockExam-Tool

- [x] Eigenes Klausurfenster mit Bogen, Uhr (Pause, Zeit über dem Limit), Abgabe und Vollbild; Stand bleibt beim Schließen erhalten.
- [x] A4-Bogen aus jedem Entwurf ohne Lösungen, Schreibflächen je Kursprofil oder Aufgabe: Karos, Linien, Journal, T-Konten, Tabelle, Koordinatensystem.
- [x] Drucken, Austauschordner fürs iPad, reMarkable, GoodNotes; Abgabe als PDF oder Fotos.
- [x] Handschrift wird ohne Kenntnis der Lösungen abgeschrieben und vor der Bewertung von der Person kontrolliert.
- [x] Ergebnis verdeckt bis zum Auspacken, mit und ohne Folgefehler, Rangliste der eigenen Klausuren, korrigierte Klausur als PDF.
- [x] Vor dem Lesen: Seitenübersicht, leerer Bogen wird abgelehnt; danach Hinweis auf fehlende Blätter und offene Lesestellen.
- [x] Einspruch je Aufgabe nach dem Auspacken (auch bei getippten Klausuren); Fehlerliste, Lernereignisse und Rangliste ziehen mit.
- [x] Nach einem Einspruch werden Folgefehler in späteren Unterfragen desselben Falls neu geprüft.
- [x] Offene oder abgelaufene Versuche lassen sich in jedem Modus ohne Wertung verwerfen.
- [x] Zeichnungen bewertet die KI am Seitenbild.
- [ ] Rückmeldung der ersten Nutzer (Michael 27.12.: gemergt ohne eigenen Test): echte Handschrift, Rückweg vom iPad über iCloud Drive, Stift-Anmerkungen aus „Dateien“ und GoodNotes.

### H76 · Klausur vom iPad per AirDrop abgeben
**Branch:** `claude/project-thread-o56u0f` · Wunsch Michael 27.12.

- [x] Nach einmaligem Einschalten sucht das Klausurfenster in „Downloads“ und fragt vor der Abgabe nach. Kein Cloud-Dienst nötig.
- [x] Erkannt wird die Kennung `SH-…` im Dateinamen oder im gedruckten Text der PDF, nie der leere Bogen selbst.
- [x] Fehlende macOS-Erlaubnis wird mit dem Weg in die Systemeinstellungen gemeldet.
- [ ] Am Mac prüfen: Erlaubnisfrage. Mit echtem iPad: Export aus GoodNotes und „Dateien“.
- [ ] Später: QR-Code je Seite, damit auch Fotos und Exporte ohne Textebene erkannt werden.



### H77 · Update-Karte nur bei echtem Update, Abbruch mit Grund
**Branch:** `claude/project-thread-filyge` · Befund Michael 28.12.: „ich kann nicht updaten“

- [x] Ohne neue Fassung keine Karte auf der Startseite und kein Installationsknopf.
- [x] Abbruch nennt den Grund (Verbindung, Drive-Zugriff, Prüfung, Speicherplatz), Protokoll ohne Adressen.
- [x] Neuere Fassung seit der letzten Prüfung: Karte zeigt sie, statt abzubrechen.
- [x] Zurückgenommenes Update wird nach dem Neustart gemeldet.
- [ ] Echtes Update am Mac über die Karte installieren.

### H78 · Probeklausur ohne Entwurf in Klartext
**Branch:** `claude/project-thread-o56u0f` · Befund Durchgang „Holprige Stellen“ 28.12.

- [x] Statt „MCP-Client“ eine Bitte zum Kopieren und der Knopf „Claude Desktop verbinden“ (öffnet die Anleitung in den Einstellungen).


### H79 · Holprige Stellen der Oberfläche glätten
**Branch:** `claude/project-thread-yt2v46` · Wunsch Michael 28.12.

- [x] Getipptes, aufgeklappte Abschnitte und Scrollstand bleiben beim Neuzeichnen erhalten (`js/eingaben.js`).
- [x] Fehlgeschlagener ILIAS-Abgleich ist sichtbar (Hinweis auf der Startseite, roter Punkt am Knopf); Protokoll unter Einstellungen lesbar.
- [x] Einstellungen bleiben beim Ändern der Fensterhöhe in Spalten; leere Leiste auf der Startseite entfernt.
- [x] Lernplan ohne Klausurtermin nur eine Zeile; Zusammenfassung zeigt zuerst Vorlesungen.
- [x] Schein-Knopf „Karte als falsch melden“ entfernt; Einzahl, Zurück-Pfeil, Überspringen-Symbol, Reader-Name, Tabs im kleinen Fenster.
- [ ] Am Mac im App-Fenster prüfen.


### H80 · Fragen direkt neben der Vorlesung (Tab „Fragen“ im Reader)
**Branch:** `claude/project-thread-2ap8k7` · Wunsch Michael 22.12., Konzept freigegeben 27.12.

- [x] Der Chat zum Dokument steht im Reader als Tab neben „Teste mich“, bleibt gespeichert und kennt die aufgeschlagene Seite.
- [x] Die Seite geht als Bild mit: Formeln, Grafiken und gescannte PDFs; Fragen und Bewertung unter „Teste mich“ gehen damit auch bei Scans.
- [x] Allgemeinwissen und stoffunabhängige Lerntipps stehen getrennt von der Antwort, Erfahrungsberichte nur mit hinterlegter Quelle.
- [x] Fachfragen kommen von selbst in den Lernstand (Nachfrage, Thema vermutet, korrigierbar).
- [x] Einzelne Fragen ändern, neu stellen und löschen; Seitenangaben springen im Dokument; „Dazu üben“.
- [x] „Mit Claude besprechen“ nimmt die letzten Fragen und Antworten mit.
- [x] Am MacBook mit echter KI geprüft (28.12.): 20 Fragen, 6 bis 14 s; Befunde nachgebessert (Scrollen, Absturz bei gleichzeitigen Seitenbildern, Claude-Auftrag, Scans, Tipp-Häufigkeit).
- [ ] Offen: echte Handschrift.
- [ ] Später: eigene PDF-Anzeige, damit die App die Seite beim Scrollen selbst erkennt und Text markierbar ist.

### H81 · Zweiter Durchgang: Kleinigkeiten der Oberfläche
**Branch:** `claude/project-thread-yt2v46` · Wunsch Michael 01.01.

- [x] Startguide ist deckend; die Seite scheint nicht mehr durch den Text.
- [x] Kachel sagt „Angefangen“ bzw. „Alles erledigt“ statt „Noch nicht gestartet“, sobald etwas abgehakt ist.
- [x] Doppeltes entfernt: „Modul aus ILIAS hinzufügen“ in der Seitenleiste, „● Live aus ILIAS“, Überschrift und Zählung in der Dateiliste, „Lernthema erstellen“ in jeder Zeile.
- [x] Einstellungen: nur der gewählte KI-Anbieter und die Grundzeilen von ecoreps sind aufgeklappt.
- [x] Einzahl, Prozent mit Abstand, Jahr bei alten Dateien, Silbentrennung, ein Aufklapp-Pfeil, eine Reihe im kleinen Fenster.
- [x] Formeln mit Hoch- und Tiefstellung (`js/formeltext.js`) in Lernseiten, KI-Antworten, Probeklausur, Klausurfenster und Aufgabenpool; Fettdruck auch in Formel-, Begriffs- und Listenblöcken.
- [x] Offener Chat verdeckt weder Tableiste noch Kopf; „Heute dran“ bricht mit zwei Listen nicht mehr in den Chips um.
- [x] Am Mac im App-Fenster mit echten Kursdaten geprüft.

### H82 · Anzeige „Uni-VPN verbunden“
**Branch:** `claude/project-thread-y3g6b3` · Wunsch Michael 30.12. (baut auf H72 auf)

- [x] Steht der Uni-VPN, verschwindet der Hinweis „Außerhalb des Campusnetzes …“ auf der Startseite; stattdessen steht dort „Uni-VPN verbunden“.
- [x] Verbinden oder Trennen im Cisco-Client erscheint ohne Neuladen (beim Zurückkehren ins Fenster, sonst nach höchstens 30 Sekunden).
- [x] Ein pausierter Abgleich läuft nach dem Verbinden gleich an; Einstellungen › Uni-VPN zeigt „Verbunden“ statt des Knopfs.
- [x] Ist der Cisco-Client installiert, hat der Hinweis immer den Knopf „Uni-VPN verbinden“, nicht erst bei pausiertem Abgleich (Michael 01.01.).
- [x] Am Mac mit dem echten Client angesehen (01.01., Anzeige ohne den Knopf).

### H83 · Sortierung der Vorlesungen und Übungen nach Nummer
**Branch:** `claude/project-thread-vtwbn5` · Wunsch Michael 30.12. (Themenbaum „Sortierung“)

- [x] Nummern auch ohne Stichwort erkennen („MAN 301_2026_04_…“, „Ex 01“, „3 - Titel“); Kursnummer, Jahr und Datum zählen nicht.
- [x] Namen natürlich vergleichen: E2 vor E10; Leerzeichen, „_“ und „-“ zählen gleich.
- [x] Dateien ohne Nummer stehen hinter den nummerierten, nach ILIAS-Datum, dann Name; neue Anker folgen derselben Folge.
- [x] Gilt auch für Ordnernamen (VL2 vor VL10) und für von Hand verschobene Dateien.
- [ ] Offen: am Mac im Kurs Strategic and International Management ansehen.

### H84 · Rückfragen zur Bewertung (Mini-Chat unter „Teste mich“)
**Branch:** `claude/project-thread-2ap8k7` · Wunsch Michael 30.12., Ansatz freigegeben 01.01.

- [x] Bewertung getrennt in „Stimmt“, „Fehlt“ und „Falsch“, mit Bezug auf die eigene Formulierung; ältere Runden bleiben lesbar.
- [x] Sachlich Richtiges, das nicht im Material steht, erscheint als „Passt, steht nicht im Material“ statt unter „Falsch“ und senkt das Urteil nicht (Michael 02.01.).
- [x] Unter jeder bewerteten Aufgabe lässt sich nachfragen, mehrfach hin und her; der Verlauf bleibt bei der Aufgabe gespeichert, einzelne Rückfragen sind löschbar.
- [x] Urteil und Fehlerliste ändern sich durch Rückfragen nicht; im Lernstand steht höchstens „nachgefragt“ je Aufgabe.
- [x] Modellwahl „Schnell“ oder „Gründlich“ und Kontextwahl Seite oder ganzes Dokument, auch im Tab „Fragen“; Übungsaufgaben bringen ihre Quellseite mit.
- [x] Beide Chats lesen Lernstand und Lernprofil und vermerken, was unklar war (Wunsch Michael 01.01.).
- [x] Die Bewertung liefert das Thema mit (als vermutet markiert, unter „Meine Fehler“ korrigierbar), damit bewertete Antworten im Lernstand auftauchen.
- [x] Zusammenfassungen und Suchfragen zählen nicht als Nachfrage.
- [ ] Am Mac mit echter KI prüfen.
- [ ] Später: dasselbe in Probeklausur und „Meine Fehler“.

### H85 · Feedback aus der App
**Branch:** `claude/project-thread-yhva9z` · Wunsch Michael 02.01.

- [x] Knopf „Feedback geben“ oben rechts und unter Einstellungen › Über die App; ein nicht gesendeter Entwurf bleibt erhalten.
- [x] Gesendet werden nur Nachricht, freiwilliger Kontakt und App-Version, und nur auf Klick. Im Demo-Modus nichts.
- [x] Eigener Dienst (`tools/feedback`) mit passwortgeschützter Ansicht, ohne Kennung und IP-Adressen.
- [x] Dienst eingerichtet, Datenschutzseite ergänzt, echt gegen den Dienst gesendet (02.01.).
- [ ] Offen: den Knopf in der installierten App ansehen.
- Nicht enthalten: Zählung der Nutzer (zurückgestellt).

### H88 · Folien werden beim schnellen Blättern weiß
**Branch:** `claude/project-thread-auulbu` · Fehlermeldung Michael 01.01. (Themenbaum „Fehler bei Vorschau“)

- [x] Gehaltene Pfeiltaste im Reader lädt nicht mehr je Seite einen neuen PDF-Rahmen; es lädt immer nur einer, danach die zuletzt gewählte Seite.
- [x] Ein Rahmen, der noch lädt, wird nie entfernt, auch nicht beim Schließen des Readers (das ließ WebKit hängen).
- [x] Bis die neue Folie geladen ist, bleibt die alte stehen; die Seitenzahl läuft sofort mit.
- [ ] Am Mac im App-Fenster nachgestellt (vorher weiß, nachher nicht).
