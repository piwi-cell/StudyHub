"""Anmeldung und Abgleich im Hintergrund, damit die Oberfläche nicht blockiert. Immer nur eine Aufgabe zugleich."""

import threading
import time
from pathlib import Path

import core
from ecoreps import fetch, pipeline, store, takeout

_lock = threading.Lock()
_thread: threading.Thread | None = None
_stop = threading.Event()
_state: dict = {"aufgabe": None, "kurs": None, "fortschritt": None, "ergebnis": None, "fehler": None}


def running() -> bool:
    return _thread is not None and _thread.is_alive()


def login_running() -> bool:
    return running() and _state["aufgabe"] == "anmeldung"


def _start(task: str, slug: str, work) -> bool:
    global _thread
    with _lock:
        if running():
            return False
        _stop.clear()
        _state.update(aufgabe=task, kurs=slug, fortschritt=None, ergebnis=None, fehler=None, anmelden=False,
                      start=time.time())

        def worker():
            try:
                _state["ergebnis"] = work()
            except takeout.TakeoutError as error:
                _state["fehler"] = str(error)
            except fetch.LoginRequired as error:
                core.log(f"ecoreps: {task}: {error}")
                store.set_logged_in(False)
                _state["fehler"], _state["anmelden"] = str(error), True
            except Exception as error:
                _state["fehler"] = str(error)
                core.log(f"ecoreps: {task} fehlgeschlagen: {error}")

        _thread = threading.Thread(target=worker, daemon=True, name=f"ecoreps-{task}")
        _thread.start()
        return True


def _entry_slug() -> str:
    """Kursseite für Anmeldung und Kursliste: erster eingetragener Kurs, sonst ein bekannter Einstieg."""
    return next(iter(sorted(store.course_folders())), fetch.ENTRY_SLUG)


def _load_my_courses() -> list[dict]:
    with fetch.Client(_entry_slug()) as client:
        courses = client.my_courses()
    store.save_my_courses(courses)
    return courses


def start_login(slug: str | None = None) -> bool:
    """Anmelden und danach gleich die Kursliste des Kontos holen (scheitert sie, bleibt die Anmeldung gültig)."""
    slug = store._slug(slug) if slug else _entry_slug()

    def work():
        user = fetch.login(slug, progress=lambda text: _state.update(fortschritt={"text": text}))
        _state["fortschritt"] = {"text": "Lese deine Kurse bei ecoreps …"}
        try:
            _load_my_courses()
        except Exception as error:
            core.log(f"ecoreps: Kursliste nicht geladen: {error}")
        return {"nutzer": user}

    return _start("anmeldung", slug, work)


def start_course_list() -> bool:
    """Kursliste des ecoreps-Kontos neu holen (Knopf „Kurse bei ecoreps suchen“)."""
    return _start("kursliste", "", lambda: {"kurse": len(_load_my_courses())})


def _sync_one(slug: str, *, pdf_only: bool = False) -> dict:
    """Einen Kurs abgleichen und den Stand für die Oberfläche festhalten."""
    def progress(done: int, total: int, title: str):
        _state["fortschritt"] = {**(_state["fortschritt"] or {}), "fertig": done, "gesamt": total, "kapitel": title}

    with fetch.Client(slug) as client:
        extra = {"pdf_only": True} if pdf_only else {}
        result = pipeline.sync_course(slug, client, stop=_stop.is_set, progress=progress, **extra)
    counts = {k: len(v) if isinstance(v, list) else v for k, v in result.items()}
    store.save_raw(store.tech_dir() / slug / "letzter-abgleich.json", {"zeit": time.time(), **counts})
    return result


def start_sync(slug: str, on_done=None, *, pdf_only: bool = False) -> bool:
    """on_done(): nach erfolgreichem Abgleich, z. B. neue PDFs in den Zielordner kopieren."""
    store._slug(slug)

    def work():
        result = _sync_one(slug, pdf_only=pdf_only)
        if on_done and result["neu"]:
            on_done()
        return result

    return _start("abgleich", slug, work)


def start_sync_all(on_done=None) -> bool:
    """Alle zugeordneten Kurse nacheinander abgleichen (eine Aufgabe, „Anhalten“ beendet alle).
    Fehler eines Kurses stehen im Ergebnis, die übrigen Kurse laufen weiter; eine abgelaufene
    Anmeldung beendet den ganzen Lauf. on_done() einmal am Ende, wenn etwas neu ist."""
    slugs = sorted(store.course_folders())
    if not slugs:
        return False

    def work():
        total = {"kapitel": 0, "neu": [], "unveraendert": 0, "fehler": [], "abgeschrieben": 0,
                 "videos": [], "videos_vorhanden": 0, "kurse": 0}
        try:
            for number, slug in enumerate(slugs, 1):
                if _stop.is_set():
                    break
                _state.update(kurs=slug, fortschritt={"kurs_nr": number, "kurse": len(slugs)})
                try:
                    result = _sync_one(slug)
                except (fetch.LoginRequired, fetch.RateLimited):  # gilt für alle Kurse: Lauf beenden
                    raise
                except Exception as error:
                    core.log(f"ecoreps: Abgleich {slug} fehlgeschlagen: {error}")
                    total["fehler"].append(f"{slug}: {error}")
                    continue
                total["kurse"] += 1
                for key, value in result.items():
                    if key in total:
                        total[key] = total[key] + value
        finally:
            if on_done and total["neu"]:
                on_done()
        return total

    return _start("abgleich", "", work)


def _package_progress(done: int, total: int, name: str) -> None:
    _state["fortschritt"] = {"fertig": done, "gesamt": total, "kapitel": name}


def start_export(target: str | None, include_videos: bool) -> bool:
    """ecoreps-Paket (Takeout) im Hintergrund schreiben, siehe takeout.py."""
    return _start("paket-export", "", lambda: takeout.export_package(
        Path(target).expanduser() if target else None, include_videos, stop=_stop.is_set,
        progress=_package_progress))


def start_import(source: str, on_done=None) -> bool:
    """ecoreps-Paket im Hintergrund einlesen. on_done(): danach neue PDFs in den Zielordner kopieren."""
    def work():
        result = takeout.import_package(Path(source), stop=_stop.is_set, progress=_package_progress)
        if on_done:
            on_done()
        return result

    return _start("paket-import", "", work)


def stop() -> None:
    _stop.set()


def _course_info(slug: str, folder: str, settings: dict) -> dict:
    """Stand eines Kurses für die Oberfläche: letzter Abgleich, Bereiche (Video-Auswahl), geladene Videos."""
    skeleton = store.load_raw(store.course_file(slug)) or {}
    off = set(settings["videos_aus"].get(slug, []))
    columns = [t for c in skeleton.get("columns", []) if (t := (c.get("title") or "").strip())]
    loaded = store.load_video_index(slug).values()
    return {"slug": slug, "ordner": folder,
            "letzter": store.load_raw(store.tech_dir() / slug / "letzter-abgleich.json"),
            "bereiche": [{"titel": title, "videos": title not in off} for title in columns],
            "videos": {"anzahl": len(loaded), "bytes": sum(v.get("bytes", 0) for v in loaded)}}


def status() -> dict:
    settings = store.load_settings()
    mine = store.my_courses() or {}
    assigned = store.course_folders()
    return {
        "laeuft": running(),
        # Kurse des ecoreps-Kontos, die noch keinem Kursordner zugeordnet sind (offen = freigeschaltet)
        "verfuegbar": [c for c in mine.get("kurse", []) if c.get("slug") not in assigned],
        "kursliste_zeit": mine.get("zeit"),
        "aufgabe": dict(_state),
        "angemeldet": fetch.has_profile() and store.logged_in() is True,  # zuletzt erkannt bzw. nicht abgelehnt
        "kurse": [_course_info(slug, folder, settings) for slug, folder in sorted(store.course_folders().items())],
        "einstellungen": settings,
    }
