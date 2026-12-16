"""Baustein „Bibliotheken“: Auslastung der UB Mannheim, Verlauf, /bib und Voll/Frei-Meldungen (Werkzeug).

Fachlogik in logic.py (auch als launchd-Skript), Endpunkte /api/libraries*, Seite #/bibliotheken.
Daten: APP_DIR/libraries/bibliothek.sqlite3 (Version 1); Version 0 lag in APP_DIR/bibliothek.sqlite3,
die Meldungs-Einstellungen in config.json → bib_alarm (jetzt features.libraries.alarm).
Deklarierte Ausnahme der Schreibgrenze: der launchd-Job unter ~/Library/LaunchAgents (über app_platform).
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import app_platform
import core
import deps
import telegram_bot
from features.contract import Context, Feature, FeatureContext, adopt_legacy
from features.libraries import logic

router = APIRouter(dependencies=[deps.api])


@router.get("/api/libraries")
def overview(ctx: FeatureContext) -> dict:
    """Auslastung der Bibliotheksbereiche: aktueller Stand und Verlauf je Wochentag/Stunde."""
    return {**logic.overview(ctx.data_dir), "demo": ctx.demo}


@router.post("/api/libraries/refresh")
def refresh(ctx: FeatureContext) -> dict:
    """Jetzt messen (höchstens einmal pro Minute, die UB aktualisiert seltener)."""
    data = logic.overview(ctx.data_dir)
    if data["stand"] and data["alterMinuten"] is not None and data["alterMinuten"] < 1:
        return {"neu": False, **data, "demo": ctx.demo}
    try:
        result = logic.sample(ctx.data_dir)
    except logic.LibraryError as error:
        raise HTTPException(502, str(error)) from None
    return {"neu": result["neu"], **logic.overview(ctx.data_dir), "demo": ctx.demo}


class Background(BaseModel):
    aktiv: bool


@router.patch("/api/libraries/background")
def background(ctx: FeatureContext, body: Background) -> dict:
    """Messen auch bei geschlossener App (launchd-Job alle fünf Minuten)."""
    if ctx.demo:
        raise HTTPException(400, "Im Demo-Modus nicht verfügbar")
    logic.background_start() if body.aktiv else logic.background_stop()
    return {"aktiv": logic.background_active()}


class Alerts(BaseModel):
    aktiv: bool | None = None
    schwelle: int | None = Field(None, ge=50, le=100)
    bereiche: list[str] | None = None


@router.patch("/api/libraries/alerts")
def alerts(ctx: FeatureContext, body: Alerts) -> dict:
    """Telegram-Meldung, wenn ein Bereich voll wird und wenn dort wieder Platz ist."""
    if body.aktiv and not core.load_config()["telegram"]:
        raise HTTPException(400, "Erst Telegram verbinden")
    logic.save_alert_settings(ctx.data_dir, body.aktiv, body.schwelle, body.bereiche)
    return logic.telegram_status()


@router.post("/api/libraries/telegram")
def telegram(ctx: FeatureContext) -> dict:
    """Den aktuellen Stand an Telegram schicken (wie die Antwort auf /bib)."""
    if not core.load_config()["telegram"]:
        raise HTTPException(400, "Erst Telegram verbinden")
    try:
        telegram_bot.send(logic.status_text(ctx.data_dir))
    except telegram_bot.TelegramError as error:
        raise HTTPException(400, f"Telegram: {error}") from None
    return {"ok": True}


def start(ctx: Context) -> None:
    """Misst, solange die App läuft (außer der launchd-Job misst schon). Nicht im Demo-Modus."""
    ctx.stopping.wait(10)
    try:
        if app_platform.job_installed(logic.LABEL) and not app_platform.job_active(logic.LABEL):
            logic.background_start()  # beim Ausschalten des Bausteins angehalten: wieder aufnehmen
        else:
            logic.background_refresh()
    except Exception as error:  # der Hintergrund-Thread darf die App nie mitreißen
        ctx.log(f"Hintergrund-Job nicht aktualisiert ({error})")
    last_error = ""
    while not ctx.stopping.is_set():
        try:
            if not logic.background_active():
                logic.sample(ctx.data_dir)
            last_error = ""
        except logic.LibraryError as error:
            if str(error) != last_error:  # nicht alle fünf Minuten dieselbe Meldung
                ctx.log(str(error))
            last_error = str(error)
        except Exception as error:  # der Hintergrund-Thread darf die App nie mitreißen
            ctx.log(f"Messung fehlgeschlagen ({error})")
        ctx.stopping.wait(logic.INTERVAL)


def on_disable(ctx: Context) -> None:
    """Ausgeschaltet: launchd-Job anhalten (bleibt eingetragen, start() nimmt ihn beim Einschalten wieder auf)."""
    if not ctx.demo and app_platform.job_installed(logic.LABEL):
        app_platform.pause_job(logic.LABEL)
        ctx.log("Messung im Hintergrund angehalten (Baustein ausgeschaltet)")


def migrate(ctx: Context, old: int) -> None:
    if old >= 1:
        return
    # Der launchd-Job schreibt sonst womöglich gerade in die Datei; er zeigt außerdem auf den alten Skriptpfad
    job = not ctx.demo and app_platform.job_installed(logic.LABEL)
    was_active = job and app_platform.job_active(logic.LABEL)
    if job:
        app_platform.remove_job(logic.LABEL)
    for suffix in ("", "-wal", "-shm", "-journal"):
        adopt_legacy(ctx, core.APP_DIR / f"{logic.LEGACY_DB}{suffix}", f"{logic.DB_NAME}{suffix}")

    def move_alarm(config: dict) -> None:
        if "bib_alarm" in config:
            entry = config.setdefault("features", {}).setdefault("libraries", {})
            entry.setdefault("alarm", config.pop("bib_alarm"))

    core.update_config(move_alarm)
    if was_active:
        logic.background_start()  # neuer Skriptpfad


FEATURE = Feature(
    id="libraries",
    name="Bibliotheken",
    kind="werkzeug",
    description="Freie Plätze in der UB Mannheim, typische Auslastung je Wochentag und Meldungen über Telegram.",
    data_version=1,
    router=router,
    ui=("libraries.js",),
    default_enabled=True,  # bis zum Katalog (Phase 1, PR 8) an, damit nichts verschwindet; danach ab Werk aus
    migrate=migrate,
    start=start,
    on_disable=on_disable,
    telegram={"bib": lambda ctx, text: logic.answer_bib(ctx.data_dir, text)},
    run_in_demo=False,  # Demo-Modus und Tests rufen die Seite der UB und Telegram nie ab
)
