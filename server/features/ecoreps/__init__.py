"""Baustein „ecoreps“ (Quelle): Kurs-Tab mit der Kursseite, Videos aufklappbar wie auf ecoreps.

Erster Teil von Schritt E. Abgleich, Anmeldung, Einstellungen und der Linkdienst für die PDF-Videokarten
liegen noch im Kern (server/ecoreps/, /api/ecoreps* in app.py) und ziehen später hierher um.
Daten: keine eigenen; die Seite entsteht aus APP_DIR/ecoreps/<kürzel>/ (Rohdaten, Bilder, Abschriften) und den
geladenen Videos im Zielordner (ecoreps.site).
"""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

import deps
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
                              lambda v: f"{base}/video/{v}{token}" if site.local_video(slug, v) else None)
    except store.StoreError as error:
        raise HTTPException(404, str(error)) from None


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


def overview(ctx: Context, course: CourseView) -> dict:
    """Kürzel des ecoreps-Kurses, der diesem Kursordner zugeordnet ist (der Tab erscheint nur dann)."""
    for slug, folder in store.course_folders().items():
        if folder == course.name and store.course_file(slug).is_file():
            return {"kurs": slug}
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
)
