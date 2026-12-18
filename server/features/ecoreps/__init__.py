"""Baustein „ecoreps“ (Quelle): Kurs-Tab mit der Kursseite, Videos aufklappbar wie auf ecoreps.

Erster Teil von Schritt E. Abgleich, Anmeldung, Einstellungen und der Linkdienst für die PDF-Videokarten
liegen noch im Kern (server/ecoreps/, /api/ecoreps* in app.py) und ziehen später hierher um.
Daten: keine eigenen; die Seite entsteht aus APP_DIR/ecoreps/<kürzel>/ (Rohdaten, Bilder, Abschriften) und den
geladenen Videos im Zielordner (ecoreps.site).
"""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

import app_platform
import deps
import studyhub
from ecoreps import site, store
from features.contract import Context, CourseView, Feature

router = APIRouter(dependencies=[deps.api])


def _slug(kurs: str) -> str:
    if kurs not in store.course_folders():
        raise HTTPException(404, "ecoreps-Kurs nicht gefunden")
    return kurs


@router.get("/api/ecoreps/seite/{kurs}", response_class=HTMLResponse)
def page(kurs: str) -> str:
    """Kursseite für den Tab (im iframe); Bilder und Videos über die Medien-Endpunkte mit Sitzungs-Token."""
    slug, token = _slug(kurs), f"?t={quote(deps.TOKEN)}"
    base = f"/api/ecoreps/medien/{quote(slug)}"
    try:
        return site.page_html(slug, lambda p: f"{base}/bild/{quote(p.name)}{token}",
                              lambda v: f"{base}/video/{v}{token}" if site.local_video(slug, v) else None,
                              lambda v: f"{base}/video/{v}/oeffnen{token}",
                              f"/api/ecoreps/seite/{quote(slug)}/stand{token}")
    except store.StoreError as error:
        raise HTTPException(404, str(error)) from None


@router.post("/api/ecoreps/seite/{kurs}/stand")
def save_progress(kurs: str, art: str, id: str, an: bool) -> dict:
    """Kapitel abhaken (art=erledigt) oder Thema einklappen (art=zu); Antwort: der ganze Lernstand."""
    slug = _slug(kurs)
    try:
        return store.set_progress(slug, art, id, an)
    except store.StoreError as error:
        raise HTTPException(400, str(error)) from None


@router.get("/api/ecoreps/medien/{kurs}/bild/{name}")
def image(kurs: str, name: str) -> FileResponse:
    try:
        return FileResponse(site.image_by_name(_slug(kurs), name))
    except store.StoreError as error:
        raise HTTPException(404, str(error)) from None


@router.get("/api/ecoreps/medien/{kurs}/video/{vimeo_id}")
def video(kurs: str, vimeo_id: str) -> FileResponse:
    """Geladenes Video; FileResponse beantwortet Range-Anfragen (Spulen im Player)."""
    path = site.local_video(_slug(kurs), vimeo_id)
    if not path:
        raise HTTPException(404, "Video nicht geladen")
    return FileResponse(path, media_type="video/mp4")


@router.post("/api/ecoreps/medien/{kurs}/video/{vimeo_id}/oeffnen")
def play(kurs: str, vimeo_id: str) -> dict:
    """Geladenes Video in QuickTime öffnen."""
    path = site.local_video(_slug(kurs), vimeo_id)
    if not path:
        raise HTTPException(404, "Video nicht gefunden: noch nicht geladen, gelöscht oder verschoben")
    app_platform.play_video(path)
    return {"ok": True}


@router.post("/api/ecoreps/seite/{kurs}/browser")
def open_in_browser(kurs: str) -> dict:
    """Kursseite als Datei im Zielordner auffrischen und im Browser öffnen; sie läuft auch ohne StudyHub."""
    slug = _slug(kurs)
    folder = store.course_folders()[slug]
    try:
        relative = site.write_site(slug, folder)
        path = store.video_root(folder).parent / relative
    except store.StoreError as error:
        raise HTTPException(409, str(error)) from None
    except OSError as error:
        raise HTTPException(500, f"Kursseite ließ sich nicht schreiben: {error}") from None
    app_platform.open_url(path.resolve().as_uri())
    return {"ok": True, "datei": f"{folder}/{relative}"}


def overview(ctx: Context, course: CourseView) -> dict:
    """Kürzel und geladene Videos des ecoreps-Kurses, der diesem Kursordner zugeordnet ist (nur dann gibt es
    Tab und Kachel)."""
    for slug, folder in store.course_folders().items():
        if folder == course.name and store.course_file(slug).is_file():
            return {"kurs": slug, "videos": studyhub.escape_tree(site.local_videos(slug))}
    return {}


FEATURE = Feature(
    id="ecoreps",
    name="ecoreps",
    kind="quelle",
    description="ecoreps-Kurse als PDFs mit Videokarten und als Kursseite mit aufklappbaren Videos, offline.",
    router=router,
    ui=("ecoreps.js",),
    existed_before=True,  # Bestandsinstallationen behalten ihn eingeschaltet (features.adopt_installation)
    overview=overview,
    on_course_renamed=lambda ctx, old, new: store.rename_folder(old, new),
)
