"""Bausteinvertrag: Deklaration eines Bausteins (Feature) und sein Laufzeitkontext (Context).

Ein Baustein ist ein Paket server/features/<id>/ und exportiert genau ein Objekt FEATURE. Er importiert
core, deps und Kerndienste (ai, claude_cli, markdown_docs, integrations, telegram_bot), nie einen anderen
Baustein und nie app. Ab Werk ist jeder Baustein aus (Lean-Grundversion); eingeschaltet wird im Katalog.
"""

import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from fastapi import APIRouter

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
class Feature:
    id: str
    name: str  # Anzeigename (Deutsch)
    kind: Literal["quelle", "werkzeug", "ziel", "kontext"]
    description: str  # ein Satz für den Katalog
    data_version: int = 1  # Datenformat in APP_DIR/<id>/; migrate() hebt ältere Stände an
    router: APIRouter | None = None  # Pflicht: APIRouter(dependencies=[deps.api])
    ui: tuple[str, ...] = ()  # Skripte unter ui/studyhub/features/, z. B. ("cards.js",)
    default_enabled: bool = False  # Lean-Grundversion: Bausteine sind ab Werk aus
    migrate: Callable[[Context, int], None] | None = None  # (ctx, alte Version) -> Daten auf data_version
    start: Callable[[Context], None] | None = None  # Hintergrundarbeit im eigenen Thread, endet bei ctx.stopping
    on_course_renamed: Callable[[Context, str, str], None] | None = None  # (ctx, alt, neu)
    overview: Callable[[Context, str], dict] | None = None  # Beitrag zu /api/studyhub je Kurs
    telegram: Mapping[str, Callable[[str], str]] = field(default_factory=dict)  # Befehl -> Antwort
    requires: tuple[str, ...] = ()  # Fähigkeiten aus app_platform.capabilities(), z. B. "goodnotes"
    run_in_demo: bool = True  # False: start() und telegram entfallen im Demo-Modus


class ContractError(Exception):
    """Ein Baustein hält den Vertrag nicht ein; die App startet dann nicht."""
