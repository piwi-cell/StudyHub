# StudyHub – Oberfläche (Soft Glass)

Die einzige Oberfläche der App (die frühere klassische Ansicht ist entfernt). Ohne Server läuft sie
mit Beispieldaten, ohne Build-Schritt.

## Öffnen

- **Nur Design (Beispieldaten):** Doppelklick auf `index.html`.
- **Mit echten Daten:** App starten (`.venv/bin/python main.py --demo --browser` oder ohne `--demo`).
  StudyHub läuft unter `/ui/studyhub/index.html?t=<Sitzungs-Token>`; `/` leitet dorthin weiter.

## Bausteine (`js/features.js`)

Abschaltbare Funktionen (Gegenstück zu `server/features/`) melden sich mit `FEATURES.register({ id, kursTabs,
kopfChips, seiten, panels, themaKnoepfe, aktionen, tasten, tour })` an; Skript unter `features/<id>.js`, in `index.html` nach
`js/features.js` und vor `js/app.js`. `app.js` liest Tabs, Hinweise im Kopfband, Seiten im Register, Panel-Knöpfe,
Klick-Aktionen und Tastenkürzel aus der Registry. Eingeschaltet ist, was `/api/studyhub` unter `features` meldet;
ohne Server (Beispieldaten) sind alle registrierten Bausteine sichtbar. Eigener Zustand: `zustand.features.<id>`.
Bausteine bisher: `features/cards.js` (Tab und Hinweis „fällig“ im Kopfband, Knöpfe im Tab „Zusammenfassung“, Anki),
`features/chat.js` (Panel „Chat mit Claude“), `features/libraries.js` (Seite „Bibliotheken“).

## Echte Daten (`js/live.js`)

Mit Sitzungs-Token holt StudyHub alles aus der lokalen API (`server/app.py`, Format: `docs/studyhub-api.md`):

| Bereich | Quelle |
|---|---|
| Register, Module, Startseite, alle Tabs | `GET /api/studyhub` (ersetzt `DATEN` und `MODUL_DETAILS`) |
| Lernplan-Status und Notizen: bei echten Kursen im Tab „Dokumente“ (Haken = erledigt, Chip für „in Arbeit“ / „nochmal üben“); ein eigener Tab „Lernplan“ nur im Beispielmodul | `PATCH /api/studyhub/lernplan` (gespeichert auf dem Server) |
| Top-Bar: Synchronisieren | `/api/sync`, danach `/api/status` bis fertig (im Demo-Modus nur simuliert) |
| Dokumente öffnen, im Finder zeigen | `/api/open`, `/api/reveal` |
| Suche oben (Dateinamen und Text) | `GET /api/search?q=` → `{ treffer: [{ pfad, name, kurs, seite, ausschnitt }], ausstehend }` |
| Frage zu einem Dokument (im Lernthema) | `/api/ai/run` mit `task: "qa"`, `question`; Antworten in `themen[].fragen` |
| Weitergeben (im Lernthema) | `POST /api/share` `{ path, task: "thema" \| "summary" \| "flashcards" \| "original", target: "telegram" \| "remarkable" }` |
| Lernthema (Kernidee, Formeln, Klausurfalle, Einfacher erklären) | `/api/ai/run` mit `task: "thema"` |
| Karteikarten erstellen | `/api/ai/run` mit `task: "flashcards"` |
| Skills mit KI über den ganzen Kurs | `POST /api/studyhub/skill-erstellen` |
| Karteikarten mit Lernstand (SM-2), Anki, Textdateien | `/api/cards/*`, `/api/anki/*` |
| Klausurtermin im Modulkopf | `PATCH /api/studyhub/klausur` |
| Seite „Bibliotheken“ (Baustein `features/libraries.js`): Auslastung der UB, Verlauf je Wochentag, Telegram-Bot (`/bib`, Meldungen voll/wieder Platz) | `/api/libraries*`, `/api/telegram/connect` |
| Eigene Zusammenfassungen (schreiben, hochladen) | `POST /api/summaries`, `POST /api/upload` mit `art=zusammenfassung` |
| Mikrofon aus dem App-Fenster | `POST /api/studyhub/open-browser` öffnet StudyHub an derselben Stelle im Browser |
| Seiten „Kurse“ und „Einstellungen“ (`js/einstellungen.js`) | `/api/courses`, `/api/settings`, `/api/account`, `/api/ai/providers`, `/api/telegram/*` |

Finanzmathematik bleibt nur im Demo-Modus (`--demo`) als **Beispielmodul** sichtbar, mit echten Daten nicht.
Karten-Bewertungen speichert der Server (SM-2): geübt werden fällige und neue Karten; „Nochmal“ markiert zusätzlich den Lernplan.
Das Mikrofon geht nur im Browser, nicht im nativen App-Fenster.

## Was drin ist

- **Top-Bar:** Suche (⌘K), ILIAS-Status, simuliertes „Synchronisieren“
- **Register links:** Semester, Module mit Lernstand, darunter „Kurse“ und „Einstellungen“
- **Startseite:** Begrüßung, nächste Klausur, „Heute dran“, Modul-Kacheln
- **Modul Finanzmathematik** mit Kopfband (Fortschritt, „Weiterlernen“, Hinweise der Bausteine wie fällige Karten)
  und Tabbar `Dokumente Lernplan ┃ Zusammenfassung Karteikarten +` (frühere „Übersicht“ entfällt; alte Links
  auf `/uebersicht` öffnen den ersten Tab)
  - **Dokumente:** gruppiert nach Vorlesung, Tutorium, Übung & Zusatz, mit „neu“-Badge
  - **Lernplan:** Gesamtfortschritt, Filter, Status antippen (offen → in Arbeit → erledigt → nochmal üben),
    Notizen, Tutorien/Übungen aufklappbar mit Mini-Balken
  - **Zusammenfassung:** Themenliste mit Ampel, Kernidee, Formeln, Klausurfalle, Quelle;
    Aktionen Karten erstellen, Abfragen lassen, Einfacher erklären, Vorlesen
  - **Karteikarten:** Themen-Filter, Antwort zeigen, Nochmal / Schwer / Gewusst
    (Tastatur: Leertaste, 1, 2, 3). „Nochmal“ markiert den Eintrag im Lernplan.
  - **+ Skill hinzufügen:** Probeklausur, Formelsammlung, Mindmap, Glossar, Übungsaufgaben.
    Hinzugefügte Skills erscheinen als eigener Tab. Ohne Zusammenfassung sind abhängige Skills ausgegraut
    (zum Zeigen: Knopf „Ansicht ohne Zusammenfassung“).

## Dateien

| Datei | Inhalt |
|---|---|
| `css/styles.css` | Alle Design-Tokens als CSS-Variablen ganz oben, danach die Komponenten |
| `js/daten.js` | Mock-Daten (Semester, Module, Finanzmathematik mit Lernplan, Themen, Karten) |
| `js/icons.js` | Linien-Icons als SVG |
| `js/formeltext.js` | Hoch- und Tiefstellung in einfachen Formeln (`x^2`, `K_0`) |
| `js/live.js` | Anbindung an die echte App (`/api/studyhub`, KI, Lernplan speichern) |
| `js/einstellungen.js` | Seiten „Kurse“ und „Einstellungen“ im StudyHub-Design |
| `js/app.js` | Seiten, Tabs, Navigation (`#/modul/fima/dokumente`) und Klicks |

Bereich: Oberfläche.
