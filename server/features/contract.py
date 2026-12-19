"""Bausteinvertrag: Deklaration eines Bausteins (Feature) und sein Laufzeitkontext (Context).

Ein Baustein ist ein Paket server/features/<id>/ und exportiert genau ein Objekt FEATURE. Er importiert
core, deps und Kerndienste (ai, claude_cli, markdown_docs, integrations, telegram_bot), nie einen anderen
Baustein und nie app. Ab Werk ist jeder Baustein aus (Lean-Grundversion); eingeschaltet wird im Katalog.
"""

import os
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request

ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,30}$")  # zugleich Ordnername unter APP_DIR
KINDS = ("quelle", "werkzeug", "ziel", "kontext")  # Arten laut Gesamtvision


@dataclass(frozen=True)
class Context:
    """Was ein Baustein zur Laufzeit bekommt. Pfade nur hierüber, nie als Modulkonstante beim Import."""

    data_dir: Path  # APP_DIR/<id>/, beim Start angelegt; der Baustein schreibt nur hier
    demo: bool
    stopping: threading.Event  # gesetzt, wenn die App endet oder der Baustein ausgeschaltet wird
    log: Callable[[str], None]  # core.log mit Präfix "<Name>: "


@dataclass(frozen=True)
class CourseView:
    """Was der Hook overview über einen Kurs bekommt (einmal berechnet, für alle Bausteine gleich)."""

    name: str  # Kursordner
    files: list[dict]  # sichtbare Dateien des Kurses wie /api/files (path, name, folder, …), Lernplan-Reihenfolge
    ai_entries: dict[str, dict]  # Pfad → KI-Cache-Eintrag (nur lesen)


@dataclass(frozen=True)
class Feature:
    id: str
    name: str  # Anzeigename (Deutsch)
    kind: Literal["quelle", "werkzeug", "ziel", "kontext"]
    description: str  # ein Satz für den Katalog
    data_version: int = 1  # Datenformat in APP_DIR/<id>/; migrate() hebt ältere Stände an
    router: APIRouter | None = None  # Pflicht: APIRouter(dependencies=[deps.api])
    ui: tuple[str, ...] = ()  # Skripte unter ui/studyhub/features/, z. B. ("cards.js",)
    default_enabled: bool = False  # Lean-Grundversion: Bausteine sind ab Werk aus
    existed_before: bool = False  # war vor dem Bausteinvertrag fester Teil von StudyHub: Bestand behält ihn an
    migrate: Callable[[Context, int], None] | None = None  # (ctx, alte Version) -> Daten auf data_version
    start: Callable[[Context], None] | None = None  # Hintergrundarbeit im eigenen Thread, endet bei ctx.stopping
    on_disable: Callable[[Context], None] | None = None  # beim Ausschalten, z. B. Hintergrund-Job anhalten
    on_course_renamed: Callable[[Context, str, str], None] | None = None  # (ctx, alt, neu)
    # Beitrag zu /api/studyhub je Kurs (details[<Modul>].features.<id>); optional mit "info" (Zeile der
    # Kurskachel) und "heute" ([{text, tab, icon, gewicht}] für „Heute dran“, Text ohne Kursnamen, HTML-maskiert)
    overview: Callable[[Context, CourseView], dict] | None = None
    telegram: Mapping[str, Callable[[Context, str], str]] = field(default_factory=dict)  # Befehl -> (ctx, Text)
    # Ereignisse aus core/events.py (z. B. "datei.neu") -> (ctx, Ereignis {id, kind, created, path, …}); zugestellt
    # nur, solange der Baustein aktiv ist, auch was der Hintergrund-Abgleich ohne laufende App gemeldet hat
    events: Mapping[str, Callable[[Context, dict], None]] = field(default_factory=dict)
    requires: tuple[str, ...] = ()  # Fähigkeiten aus app_platform.capabilities(), z. B. "goodnotes"
    run_in_demo: bool = True  # False: start() und telegram entfallen im Demo-Modus


class ContractError(Exception):
    """Ein Baustein hält den Vertrag nicht ein; die App startet dann nicht."""


def feature_context(request: Request) -> Context:
    """FastAPI-Abhängigkeit für Endpunkte eines Bausteins: sein Context (gesetzt vom Wächter der Registry).
    Nutzung: def endpunkt(ctx: FeatureContext)."""
    return request.state.feature_context


FeatureContext = Annotated[Context, Depends(feature_context)]


def adopt_legacy(ctx: Context, legacy: Path, name: str) -> None:
    """Migration: Datei vom alten Ort (vor dem Baustein) nach ctx.data_dir/name verschieben (os.replace, nie
    löschen). Liegt dort schon eine Datei, bleibt sie; der alte Stand kommt als <name>.alt daneben."""
    if not legacy.exists():
        return
    target = ctx.data_dir / name
    if target.exists():
        os.replace(legacy, target.with_name(f"{name}.alt"))
        ctx.log(f"{legacy.name}: neuer Ort schon belegt, alter Stand liegt als {name}.alt daneben")
        return
    os.replace(legacy, target)
    ctx.log(f"{legacy.name} in den Datenordner des Bausteins verschoben")
