"""Zwischenstand für Abläufe aus mehreren KI-Anfragen (Auswertung, Zweitlösung).

Bricht eine Anfrage ab, z. B. am Nutzungslimit, bleiben die fertigen Antworten der anderen liegen. Der nächste Versuch
fragt nur nach, was fehlt. Nach Erfolg werden die Einträge gelöscht, ein erneuter Lauf fragt also wieder frisch.
"""

import hashlib
import json
import time
from collections.abc import Callable
from pathlib import Path

import ai
import core

FILE = "ki-zwischenstand.json"
MAX_ENTRIES = 100


class Resume:
    def __init__(self, data_dir: Path | None):
        self.file = data_dir / FILE if data_dir else None
        self.used: set[str] = set()

    def ask[T](self, provider: str, system: str, prompt: str, schema: dict, model: str | None,
            parse: Callable[[object], T]) -> T:
        """Antwort holen und mit `parse` prüfen. Nur eine gültige Antwort wird aufgehoben."""
        if not self.file:
            return parse(ai.complete(provider, system, prompt, schema, model))
        parts = json.dumps([provider, model, system, prompt, schema], ensure_ascii=False)
        key = hashlib.sha256(parts.encode("utf-8")).hexdigest()
        self.used.add(key)
        stored = core.load_json(self.file, {}).get(key)
        if stored:
            return parse(stored["antwort"])
        output = ai.complete(provider, system, prompt, schema, model)
        result = parse(output)
        with core.locked(self.file):
            data = core.load_json(self.file, {})
            data[key] = {"zeit": time.time(), "antwort": output}
            core.save_json(self.file, dict(list(data.items())[-MAX_ENTRIES:]))
        return result

    def done(self) -> None:
        """Der ganze Ablauf ist gespeichert, der Zwischenstand wird nicht mehr gebraucht."""
        if not self.file or not self.file.exists():
            return
        with core.locked(self.file):
            data = core.load_json(self.file, {})
            core.save_json(self.file, {key: value for key, value in data.items() if key not in self.used})
