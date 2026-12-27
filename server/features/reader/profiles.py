"""Kursprofile für Probeklausuren: Aufbau, Stil und Bewertungsregeln als Daten statt im Code.

Ein neuer Kurs braucht nur eine weitere JSON-Datei in `profile/`. `allgemein.json` gilt immer, das Kursprofil ergänzt
es. Profile enthalten Formatregeln, nie Kursmaterial, Aufgaben oder Themenlisten aus fremden Unterlagen.
"""

import json
from functools import cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from features.reader.exam_layout import AnswerField, Format, ShortText

FOLDER = Path(__file__).parent / "profile"
GENERAL = "allgemein"
HIDDEN = {"erkennung", "sprueche"}  # für den KI-Client ohne Belang


class FieldRule(Format):
    """Steht eines der Wörter in der Frage, bekommt die Aufgabe dieses Antwortfeld. Die erste passende Regel gilt."""

    woerter: list[Annotated[str, Field(min_length=3)]] = Field(min_length=1)
    feld: AnswerField
    ab_punkte: float = 0  # nur für Aufgaben mit mindestens so vielen Punkten


class Sheet(Format):
    """Klausurbogen und Ergebnisansicht des Moduls."""

    papier: bool = False  # schriftliche Klausur: „Papier und iPad“ ist vorausgewählt
    sprache: Literal["de", "en"] = "de"
    standard: Literal["kariert", "liniert", "leer"] = "kariert"
    felder: list[FieldRule] = Field(default_factory=list)
    hinweise: list[ShortText] = Field(default_factory=list)
    folgefehler: bool = True  # Ergebnis zusätzlich ohne Punkte aus Folgefehlern zeigen


class Saying(Format):
    ab: int = Field(ge=0, le=100)  # Prozent
    text: ShortText


class Profile(Format):
    name: ShortText
    erkennung: list[ShortText] = Field(default_factory=list)  # Teile des Kursnamens, ohne Leer- und Sonderzeichen
    stand: ShortText
    hinweis: ShortText
    ablauf: list[str] = Field(default_factory=list)
    aufbau: list[str] = Field(default_factory=list)
    aufgaben: list[str] = Field(default_factory=list)
    kontrollen: list[str] = Field(default_factory=list)
    bewertung: list[str] = Field(default_factory=list)
    stufen: dict[str, str] = Field(default_factory=dict)
    bogen: Sheet | None = None
    sprueche: list[Saying] = Field(default_factory=list)  # beim Auspacken des Ergebnisses


def _norm(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


@cache
def load_all() -> dict[str, Profile]:
    return {file.stem: Profile.model_validate(json.loads(file.read_text(encoding="utf-8")))
            for file in sorted(FOLDER.glob("*.json"))}


def for_course(course: str) -> Profile | None:
    """Profil zum Kursnamen, z. B. „Introduction to Financial Accounting (HWS 2026)“. None ohne Treffer."""
    name = _norm(course)
    return next((p for p in load_all().values() if any(_norm(part) in name for part in p.erkennung)), None)


def label(course: str) -> dict | None:
    profile = for_course(course)
    return {"name": profile.name, "stand": profile.stand, "hinweis": profile.hinweis} if profile else None


def grading_rules(course: str) -> list[str]:
    profile = for_course(course)
    return [*load_all()[GENERAL].bewertung, *(profile.bewertung if profile else [])]


def sheet(course: str) -> Sheet:
    """Bogen des Kursprofils. Die Wortregeln des allgemeinen Profils gelten danach weiter."""
    general, profile = load_all()[GENERAL].bogen, for_course(course)
    if not profile or not profile.bogen:
        return general
    return profile.bogen.model_copy(update={"felder": [*profile.bogen.felder, *general.felder]})


def saying(course: str, percent: int) -> str:
    profile = for_course(course)
    options = (profile.sprueche if profile else []) or load_all()[GENERAL].sprueche
    return max((s for s in options if s.ab <= percent), key=lambda s: s.ab).text


def guide(course: str) -> dict:
    """Alles, was ein KI-Client zum Erstellen braucht: allgemeines Verfahren und, falls vorhanden, Kursprofil."""
    profile = for_course(course)
    return {"verfahren": load_all()[GENERAL].model_dump(exclude=HIDDEN, exclude_defaults=True),
            "kursprofil": profile.model_dump(exclude=HIDDEN, exclude_defaults=True) if profile else None}
