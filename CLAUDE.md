# CLAUDE.md – Projektregeln

Diese Datei liest Claude Code zu Beginn jeder Sitzung.
Änderungen an dieser Datei nur per Pull Request.

## Projektziel

Mac-App „StudyHub“ aus dem bestehenden ILIAS-Sync-Skript: lädt Kursdateien der Uni
Mannheim automatisch, sortiert sie und macht daraus mit KI (Claude, Gemma lokal, später
ChatGPT) Zusammenfassungen, Lernkarten und Antworten. Weitergabe an Telegram und reMarkable.

Heute gilt: **nur macOS**, bestehende Ordnerstruktur, lauffähige Demo vor Vollständigkeit.
Die ursprüngliche Roadmap (Windows, `src/`-Struktur, MCP) steht in `ISSUES.md` unter
„Nach dem Hackathon“.

## Architektur (verbindlich)

- `core/` – Kern des Skripts (ILIAS-Abgleich über PFERD, Kurse, Zielordner, Telegram,
  GoodNotes, Notion, launchd). Nur gezielte, kleine Änderungen; Verhalten wie im Original.
- `core/app_platform/` – Plattformschicht: alles, was vom Betriebssystem abhängt (Sperren, `open`,
  `osascript`, launchd). Backends `macos`, `null` (Linux/Tests), `windows` (Gerüst).
- `server/app.py` – lokale API (FastAPI). Ruft nur Funktionen aus `core/`, `ai.py` und
  `integrations.py` auf, enthält keine eigene Fachlogik.
- `server/deps.py` – gemeinsame Hilfen für `app.py` und Bausteine (Token-Prüfung `api`, `mirror_path()`, KI-Wahl).
- `server/features/` – Bausteine: je Paket `<id>/` ein `FEATURE` nach `contract.py`, eingetragen in `REGISTRY`.
  Router mit `dependencies=[deps.api]`, Daten nur unter `APP_DIR/<id>/` (über `ctx.data_dir`), keine Importe
  anderer Bausteine oder von `app`, ab Werk aus. Vertragstests in `tests/test_features.py`.
- `server/page_context.py` – Seite eines Dokuments für KI-Anfragen (Bild plus Text), `server/lernfragen.py` – Vermittler,
  über den Bausteine Fachfragen in den Lernstand melden (Reader registriert sich, kein Querimport).
- `server/lernkontext.py` – einzige Stelle, die auswählt, welche Arbeitsregeln, welcher Lernstand und welche Angaben je
  Aufgabe an die KI gehen (`docs/lernkontext.md`). Neue KI-Aufrufe zum Lernen nutzen `rules()` und `build()`.
- `server/ai.py` – KI-Anbieter hinter einer Schnittstelle (`run()`), Ergebnis-Cache pro Dateiinhalt.
- `server/integrations.py` – Weitergabe (Telegram, reMarkable, Text→PDF).
- `server/html_pdf.py`, `server/page_images.py` – HTML mit installiertem Chrome drucken, PDF-Seiten und Fotos als Bilder.
- `ui/` – Oberfläche: HTML/CSS/JS ohne Framework und ohne Build-Schritt, macOS-Optik, Dark Mode.
  Bausteine melden sich in `ui/studyhub/features/<id>.js` mit `FEATURES.register()` an (`js/features.js`:
  Kurs-Tabs, Übersichts-Kacheln, Seiten, Panels, Aktionen); feste `<script>`-Zeile in `index.html` vor `app.js`.
- `main.py` – startet Server und natives Fenster (pywebview).
- `legacy/` – Originalskript. **Nie verändern.**
- `tests/` – pytest.

## Code-Regeln

- Python 3.13 oder 3.14 (Installation und CI: 3.14; `requires-python` begrenzt nach oben), Abhängigkeiten nur über `pyproject.toml` und `uv.lock` (`uv add …`).
- **Keine neuen Abhängigkeiten ohne Rückfrage.**
- Secrets (Uni-Passwort, API-Keys, Bot-Token) nur über `keyring`. Nie in Dateien, Logs,
  API-Antworten oder Commits.
- Die API bindet nur an `127.0.0.1` und prüft bei jedem Endpunkt den Sitzungs-Token (`api`-Dependency).
- Dateipfade aus Anfragen immer über `mirror_path()` auflösen (verhindert Zugriff außerhalb des Spiegels).
- Dateien immer mit `encoding="utf-8"` lesen und schreiben.
- JSON-Dateien im Datenordner: Lesen-Ändern-Schreiben nur über `core.update_config`, `core.update_state`,
  `core.update_json` oder `with core.locked(path)` (flock, Reihenfolge bei zwei Dateien: config vor state).
  `core.save_json` ist nur atomar und sperrt nicht. Neue Speicherstellen halten sich daran (Fehlerbild F31).
- Protokoll über `core.log()`, nicht `print`.
- Betriebssystem-Aufrufe (`open`, `osascript`, `fcntl`, `getuid`) nur über `app_platform`. Noch direkt und
  als Nächstes umzustellen: `open -a`, `cupsfilter`, `mdfind` (Plattformplan Schritt 4). Hintergrund-Jobs nur über
  `app_platform.install_job()` und Verwandte (gemeinsamer Planer).
- Bezeichner Englisch, Kommentare und Texte in der Oberfläche Deutsch (wie im bestehenden Code).
- Claude-Modelle: Standard `claude-opus-5-5`, wählbar Sonnet 5.5 und Haiku 5.5. Modellnamen
  und SDK-Aufrufe nur nach aktueller Dokumentation, nie raten.

## Tests

- Vor jedem Push: `.tools/uv run pytest` und `.tools/uv run ruff check .` (beides läuft auch in der CI).
- Neue Funktionen in `core/`, `server/ai.py` und neue API-Endpunkte bekommen mindestens einen Test.
- Tests nutzen den temporären Datenordner aus `tests/conftest.py` und den Schlüsselbund im
  Speicher, nie echte Daten, echte Zugangsdaten oder echte KI-Aufrufe (Anbieter per `monkeypatch` ersetzen).
- Entwicklung mit Beispieldaten: `--demo` bzw. `ILIAS_SYNC_HOME=<Ordner>`.

## Git-Workflow

- Nie direkt auf `main` arbeiten oder pushen.
- Ein Branch pro Aufgabe, Name nach Bereich: `core/…`, `ki/…`, `ui/…`, `int/…`, z. B. `ki/chatgpt`.
- Kleine Commits, ein Pull Request pro Aufgabe; gemergt wird nach dem Test am Mac.
- Jeder Pull Request verweist auf sein Issue aus `ISSUES.md` (`H<nr>`) und füllt die PR-Vorlage aus.
- Vor jedem Pull Request einmal `./"ILIAS-Sync starten.command" --demo` starten: `main` muss immer laufen.

## Arbeitsweise mit Claude Code

1. Neue Sitzung pro Aufgabe bzw. Branch.
2. Bei Änderungen über mehrere Dateien zuerst einen Plan vorlegen.
3. Abnahmekriterien des Issues am Ende einzeln prüfen und im PR abhaken.
4. Ändern sich Orte, Abläufe oder typische Fehler, `docs/ki-einweisung.md` und `docs/fehlerbilder.md`
   mitpflegen: Daraus lernen KI-Instanzen auf den Installationen der Nutzer (MCP `studyhub_guide`).
