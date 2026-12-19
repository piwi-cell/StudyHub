# AGENTS.md – Einstieg für KI-Agenten (Codex, ChatGPT, Gemini, Claude Code u. a.)

Diese Datei ist der herstellerneutrale Einstieg. Die verbindlichen Arbeitsregeln stehen in
[`CLAUDE.md`](CLAUDE.md) (trotz des Namens für alle Agenten gültig: Architektur, Code-Regeln, Tests,
Git-Workflow). Nicht doppelt pflegen: Regeln nur dort ändern, hier nur verweisen.

## Zuerst lesen

1. [`CLAUDE.md`](CLAUDE.md): Regeln, Architektur, Bausteinvertrag (`server/features/`), Datenschutz.
2. [`ISSUES.md`](ISSUES.md): Aufgaben (`H<nr>`); jeder PR verweist auf sein Issue und hakt dessen Abnahmekriterien ab.
3. [`docs/ki-einweisung.md`](docs/ki-einweisung.md): Wo welche Daten liegen und wie sie zusammenhängen (Datenordner, Spiegel, Bausteine, Dateiformate).
4. [`docs/fehlerbilder.md`](docs/fehlerbilder.md): Katalog wiederkehrender Fehler; bei Änderungen an Orten, Abläufen oder typischen Fehlern mitpflegen.
5. [`docs/mcp.md`](docs/mcp.md), [`docs/studyhub-api.md`](docs/studyhub-api.md): MCP-Werkzeuge und lokale API (nur bei Bedarf).

## Umgebung einrichten und prüfen

Die App läuft nur auf macOS, die Tests und der Linter laufen auch unter Linux (so macht es die CI,
`.github/workflows/ci.yml`; macOS-Werkzeuge ersetzen die Tests durch Platzhalter).

- macOS: `bash scripts/setup.sh`, danach `.tools/uv run pytest` und `.tools/uv run ruff check .`.
- Linux/andere (kein `.tools/uv`; `scripts/setup.sh` bricht dort ab): `uv` installieren (CI: 0.12.19), dann
  `uv sync --locked`, `uv run ruff check .`, `uv run pytest -q`. Python 3.13 oder 3.14, `TZ=Europe/Berlin`.
- Vor jedem Push müssen beide grün sein. Stand der Prüfung dieser Datei: 442 Tests bestanden, 1 übersprungen, ruff ohne Befunde (Linux).
- Beispieldaten: `ILIAS_SYNC_HOME=<Ordner>` bzw. `--demo`. Der Start der Demo (`./"ILIAS-Sync starten.command" --demo`) geht nur am Mac.

## Regeln, die man leicht übersieht

- Keine neuen Abhängigkeiten ohne Rückfrage; nur über `pyproject.toml` und `uv.lock`.
- Secrets nur über `keyring`; nie in Dateien, Logs, API-Antworten, Commits oder Prompts. Tests nutzen den Schlüsselbund im Speicher und nie echte Daten oder echte KI-Aufrufe (Anbieter per `monkeypatch`).
- `legacy/` nie verändern. Nie direkt auf `main`; ein Branch und ein PR pro Aufgabe, PR-Vorlage ausfüllen.
- JSON-Dateien im Datenordner: Lesen-Ändern-Schreiben nur über `core.update_config`, `core.update_state`, `core.update_json` oder `with core.locked(path)`; `core.save_json` allein sperrt nicht (Details in `CLAUDE.md`, „Schreibsperre“).
- Betriebssystem-Aufrufe nur über `core/app_platform/`; Dateipfade aus Anfragen nur über `mirror_path()`; Protokoll über `core.log()`.
- Texte der Oberfläche und Kommentare Deutsch, Bezeichner Englisch; Dateien mit `encoding="utf-8"`.

## KI-Anbieter in `server/ai.py`

`ai.run()` und `ai.complete()` wählen den Anbieter (`PROVIDERS`: `claude-abo`, `claude`, `openai`, `gemini`, `gemma`).
Ein Agent ohne Claude kann also mitarbeiten, ohne dass die App umgebaut werden muss. Modellnamen und SDK-Aufrufe
nur nach aktueller Herstellerdokumentation ändern, nie raten. Der Standard-Anbieter `claude-abo` ruft die Claude-Code-CLI (`server/claude_cli.py`);
Tests ersetzen ihn per `monkeypatch`.
