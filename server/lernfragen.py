"""Vermittler zwischen Bausteinen, in denen jemand fachlich nachfragt (Chat), und dem gemeinsamen Lernstand.

Bausteine importieren einander nicht. Wer den Lernstand führt (Baustein `reader`), meldet sich mit `register` an; wer
Fragen stellt, ruft `topics`, `record` und `forget`. Ohne angemeldeten oder bei ausgeschaltetem Baustein passiert
nichts. Was davon die KI erfährt, entscheidet lernkontext.py.
"""

from collections.abc import Callable
from dataclasses import dataclass

import core


@dataclass(frozen=True)
class Keeper:
    active: Callable[[], bool]
    topics: Callable[[str], list[str]]  # Kurs → Themenliste
    record: Callable[..., str]  # (Kurs, Frage, Thema, Pfad, Seite, auffrischen, unklar, Aufgabe) → Kennung des Eintrags
    forget: Callable[[str, str], None]  # (Kurs, Kennung)
    facts: Callable[[str], list[dict]]  # Kurs → Themen mit Daten: Ergebnisse, offene Fehler, Nachfragen


_keeper: Keeper | None = None


def register(keeper: Keeper) -> None:
    global _keeper
    _keeper = keeper


def _ready() -> Keeper | None:
    return _keeper if _keeper and _keeper.active() else None


def topics(course: str) -> list[str]:
    keeper = _ready()
    return keeper.topics(course) if keeper else []


def facts(course: str) -> list[dict]:
    """Lernstand je Thema mit Daten, Schwierigkeiten zuerst (lernstand.facts); ausgewählt wird in lernkontext.py.
    Gilt auch bei ausgeschaltetem Reader: Claude Desktop meldet Ergebnisse unabhängig davon; abschalten lässt sich das
    Mitschicken in den Einstellungen."""
    return _keeper.facts(course) if _keeper else []


def record(course: str, question: str, topic: str, path: str, page: int | None, repeat: bool,
           unclear: str = "", task: str = "") -> str:
    """Frage eintragen; leer, wenn niemand den Lernstand führt. Ein Fehler hier darf die Antwort nicht verlieren."""
    keeper = _ready()
    try:
        return keeper.record(course, question, topic, path, page, repeat, unclear, task) if keeper else ""
    except Exception as error:
        core.log(f"Lernstand: Frage nicht eingetragen ({type(error).__name__})")
        return ""


def forget(course: str, ident: str) -> None:
    keeper = _ready()
    if keeper and ident:
        keeper.forget(course, ident)
