"""Anmeldung und Abgleich im Hintergrund, damit die Oberfläche nicht blockiert. Immer nur eine Aufgabe zugleich."""

import threading
import time

import core
from ecoreps import fetch, pipeline, store

_lock = threading.Lock()
_thread: threading.Thread | None = None
_stop = threading.Event()
_state: dict = {"aufgabe": None, "kurs": None, "fortschritt": None, "ergebnis": None, "fehler": None}


def running() -> bool:
    return _thread is not None and _thread.is_alive()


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
            except fetch.LoginRequired as error:
                _state["fehler"], _state["anmelden"] = str(error), True
            except Exception as error:
                _state["fehler"] = str(error)
                core.log(f"ecoreps: {task} fehlgeschlagen: {error}")

        _thread = threading.Thread(target=worker, daemon=True, name=f"ecoreps-{task}")
        _thread.start()
        return True


def start_login(slug: str) -> bool:
    store._slug(slug)
    return _start("anmeldung", slug, lambda: {"nutzer": fetch.login(slug)})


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


def stop() -> None:
    _stop.set()


def status() -> dict:
    courses = store.course_folders()
    last = {slug: store.load_raw(store.tech_dir() / slug / "letzter-abgleich.json") for slug in courses}
    return {
        "laeuft": running(),
        "aufgabe": dict(_state),
        "angemeldet": fetch.has_profile(),  # Profil vorhanden; ob die Sitzung noch gilt, zeigt erst der Abruf
        "kurse": [{"slug": slug, "ordner": folder, "letzter": last.get(slug)}
                  for slug, folder in sorted(courses.items())],
        "einstellungen": store.load_settings(),
    }
