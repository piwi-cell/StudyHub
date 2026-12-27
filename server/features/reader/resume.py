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


def by_number(output: object, key: str, count: int, merge: Callable[[dict, dict], dict] | None = None) -> list[dict]:
    """Einträge über ihre Nummer („nr“, ab 1) statt über die Reihenfolge zuordnen. Aufgaben mit mehreren Teilen
    verleiten Modelle zu mehreren Einträgen: Mit `merge` werden sie zusammengefasst, sonst ist die Antwort ungültig."""
    items = output.get(key) if isinstance(output, dict) else None
    found: dict[int, dict] = {}
    for item in items if isinstance(items, list) else []:
        number = item.get("nr") if isinstance(item, dict) else None
        if type(number) is not int or not 1 <= number <= count or (number in found and not merge):
            raise ai.AIFormatError("Die KI hat ihre Antwort nicht eindeutig zugeordnet. Erneut versuchen.")
        found[number] = merge(found[number], item) if number in found else item
    if len(found) != count:
        raise ai.AIFormatError("Die KI hat nicht zu jeder Aufgabe geantwortet. Erneut versuchen.")
    return [found[number] for number in range(1, count + 1)]


class Resume:
    def __init__(self, data_dir: Path | None):
        self.file = data_dir / FILE if data_dir else None
        self.used: set[str] = set()

    def ask[T](self, provider: str, system: str, prompt: str, schema: dict, model: str | None,
               parse: Callable[[object], T], images: list[Path] | None = None) -> T:
        """Antwort holen und mit `parse` prüfen, bei ungültiger einmal neu fragen. Nur Gültiges wird aufgehoben."""
        def request() -> tuple[object, T]:
            output = (ai.look(provider, system, prompt, images, schema, model) if images
                      else ai.complete(provider, system, prompt, schema, model))
            return output, parse(output)

        def twice() -> tuple[object, T]:
            try:
                return request()
            except ai.AIFormatError:
                return request()

        if not self.file:
            return twice()[1]
        pictures = [ai.file_hash(image) for image in images or []]
        parts = json.dumps([provider, model, system, prompt, schema, *pictures], ensure_ascii=False)
        key = hashlib.sha256(parts.encode("utf-8")).hexdigest()
        self.used.add(key)
        stored = core.load_json(self.file, {}).get(key)
        if stored:
            return parse(stored["antwort"])
        output, result = twice()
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
