"""Vermittler zwischen Bausteinen, in denen jemand fachlich nachfragt (Chat), und dem gemeinsamen Lernstand.

Bausteine importieren einander nicht. Wer den Lernstand führt (Baustein `reader`), meldet sich mit `register` an; wer
Fragen stellt, ruft `topics`, `record` und `forget`. Ohne angemeldeten oder bei
ausgeschaltetem Baustein passiert nichts.
"""

from collections.abc import Callable
from dataclasses import dataclass

import core
import ki_kontext

MAX_PROFILE = 2000  # Zeichen Lernprofil je Anfrage


@dataclass(frozen=True)
class Keeper:
    active: Callable[[], bool]
    topics: Callable[[str], list[str]]  # Kurs → Themenliste
    record: Callable[..., str]  # (Kurs, Frage, Thema, Pfad, Seite, auffrischen, unklar) → Kennung des Eintrags
    forget: Callable[[str, str], None]  # (Kurs, Kennung)
    overview: Callable[[str], str]  # Kurs → knappe Übersicht, was belegt ist und wo nachgefragt wurde


_keeper: Keeper | None = None


def register(keeper: Keeper) -> None:
    global _keeper
    _keeper = keeper


def _ready() -> Keeper | None:
    return _keeper if _keeper and _keeper.active() else None


def topics(course: str) -> list[str]:
    keeper = _ready()
    return keeper.topics(course) if keeper else []


def _profile(course: str) -> str:
    """Abschnitte „Allgemein“ und Kurs aus dem Lernprofil, ohne die leeren Zeilen der Vorlage."""
    parts = []
    for name in ("Allgemein", course):
        try:
            body = ki_kontext.read_profile(name).get("inhalt", "")
        except ki_kontext.ProfileError:
            continue
        lines = [line for line in body.splitlines() if line.strip() and not line.rstrip().endswith(":")]
        if lines:
            parts.append(f"{name}:\n" + "\n".join(lines))
    return "\n".join(parts)[:MAX_PROFILE]


def context(course: str) -> str:
    """Was die Chats über die Person wissen: Lernstand des Kurses und Lernprofil. Leer, wenn es nichts gibt."""
    keeper = _ready()
    text = ""
    try:
        overview = keeper.overview(course) if keeper else ""
        if overview:
            text += f"<lernstand>\n{overview}\n</lernstand>\n\n"
        profile = _profile(course)
        if profile:
            text += f"<lernprofil>\n{profile}\n</lernprofil>\n\n"
    except Exception as error:  # ohne Kontext antworten ist besser als gar nicht
        core.log(f"Lernstand: nicht lesbar ({type(error).__name__})")
    return text


def record(course: str, question: str, topic: str, path: str, page: int | None, repeat: bool,
           unclear: str = "") -> str:
    """Frage eintragen; leer, wenn niemand den Lernstand führt. Ein Fehler hier darf die Antwort nicht verlieren."""
    keeper = _ready()
    try:
        return keeper.record(course, question, topic, path, page, repeat, unclear) if keeper else ""
    except Exception as error:
        core.log(f"Lernstand: Frage nicht eingetragen ({type(error).__name__})")
        return ""


def forget(course: str, ident: str) -> None:
    keeper = _ready()
    if keeper and ident:
        keeper.forget(course, ident)
