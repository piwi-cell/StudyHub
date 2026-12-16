"""Gemeinsame Typen der Plattformschicht."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Job:
    """Ein Hintergrund-Job, der auch läuft, wenn die App zu ist (macOS: launchd-Agent).

    Genau eine Taktung: every_seconds (alle n Sekunden) oder at_times (feste Uhrzeiten, (Stunde, Minute)).
    """

    label: str
    program: tuple[str, ...]
    log_file: Path
    every_seconds: int | None = None
    at_times: tuple[tuple[int, int], ...] = ()
    run_at_load: bool = True  # auch beim Anmelden bzw. Einschalten sofort einmal


@dataclass(frozen=True)
class Capabilities:
    """Was diese Plattform kann; Bausteine fragen das über requires ab, die Oberfläche blendet danach aus."""

    background_jobs: bool = False  # Hintergrund-Jobs (launchd)
    goodnotes: bool = False  # Import in die GoodNotes-App
    page_images: bool = False  # PDF-Seiten als Bild (Seitenansicht für die KI)

    def as_dict(self) -> dict[str, bool]:
        return {"background_jobs": self.background_jobs, "goodnotes": self.goodnotes, "page_images": self.page_images}
