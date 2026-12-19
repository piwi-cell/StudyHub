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
                store.set_logged_in(False)
                _state["fehler"], _state["anmelden"] = str(error), True
            except Exception as error:
                _state["fehler"] = str(error)
                core.log(f"ecoreps: {task} fehlgeschlagen: {error}")

        _thread = threading.Thread(target=worker, daemon=True, name=f"ecoreps-{task}")
        _thread.start()
        return True


def start_login(slug: str) -> bool:
    store._slug(slug)
    return _start("anmeldung", slug, lambda: {"nutzer": fetch.login(
        slug, progress=lambda text: _state.update(fortschritt={"text": text}))})


def start_sync(slug: str, on_done=None) -> bool:
    """on_done(): nach erfolgreichem Abgleich, z. B. neue PDFs in den Zielordner kopieren."""
    store._slug(slug)

    def progress(done: int, total: int, title: str):
        _state["fortschritt"] = {"fertig": done, "gesamt": total, "kapitel": title}

    def work():
        with fetch.Client(slug) as client:
            result = pipeline.sync_course(slug, client, stop=_stop.is_set, progress=progress)
        counts = {k: len(v) if isinstance(v, list) else v for k, v in result.items()}
        store.save_raw(store.tech_dir() / slug / "letzter-abgleich.json", {"zeit": time.time(), **counts})
        if on_done and result["neu"]:
            on_done()
        return result

    return _start("abgleich", slug, work)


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
    return {
        "laeuft": running(),
        "aufgabe": dict(_state),
        "angemeldet": fetch.has_profile() and store.logged_in() is True,  # zuletzt erkannt bzw. nicht abgelehnt
        "kurse": [_course_info(slug, folder, settings) for slug, folder in sorted(store.course_folders().items())],
        "einstellungen": settings,
    }
