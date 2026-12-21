"""ecoreps-Quelle: Datenmodell, Druckvorlage und Ablage, mit künstlichen Antworten (keine echten Kursdaten)."""

import json
import re
import threading
import urllib.parse
from types import SimpleNamespace

import pytest

import core
from ecoreps import parse, render, store
from ecoreps.model import SOLUTION, TASK, TEXT

IMG = "https://app.ecoreps.de/v2/media/images/latex/"


def section(sid, kind="Text", image="a1", videos=(), title=None, **extra):
    return {
        "_id": sid, "type": kind, "title": title, "hasTitle": title is not None, "content": "",
        "editor": "latex", "images": [{"url": IMG + image, "size": 2}] if image else [], "mobileImages": [],
        "videos": [{"public_id": f"https://vimeo.com/{v}", "url": f"https://vimeo.com/{v}",
                    "description": None, "duration": d} for v, d in videos],
        "updatedAt": "2026-08-28T10:30:57.452Z", **extra,
    }


COURSE = {
    "url_slug": "demo", "title": "Demo-Kurs", "price": 99, "contact_mail": "info@example.com",
    "columns": [
        {"url_slug": "zusammenfassung", "id": "48", "title": "Zusammenfassung", "chapters": [
            {"_id": "c1", "title": "Grundlagen", "orderString": "1", "hasSections": False, "subchapters": [
                {"_id": "c11", "title": "Zahlungsströme", "orderString": "1,1", "hasSections": True,
                 "stats": {"videosDuration": 567}, "subchapters": [
                     {"_id": "c111", "title": "Vertiefung", "orderString": "1,1,1", "hasSections": True}]},
            ]},
        ]},
        {"url_slug": "altklausuren", "id": "49", "title": "Altklausuren nach Termin", "chapters": [
            {"_id": "c2", "title": "Aufgabe 1", "orderString": "1,1", "hasSections": True,
             "sections": [{"_id": "s9", "type": "AdminsOnly", "title": None}]},
        ]},
    ],
}
CHAPTER = {
    "_id": "c11", "title": "Zahlungsströme", "contentChangedAt": "2026-08-28T10:30:56.846Z",
    "stats": {"videosDuration": 567},
    "sections": [
        section("s1", videos=[("1006954558", 341)]),
        section("s2", image="a2"),
        section("s3", image="a3", videos=[("1006954759", 226)]),
    ],
}
EXAM = {
    "_id": "c2", "title": "Aufgabe 1", "sections": [
        section("t1", "AdminsOnly", image="t1"),
        section("l1", "ExamSolution", image="l1", title="Aufgabe 1, Lösung "),
        section("t2", "AdminsOnly", image="t2"),
        section("l2", "ExamSolution", image="l2", title="Aufgabe 2, Lösung"),
    ],
}


def test_chapter_nr():
    assert parse.chapter_nr("1,1") == "01.01"
    assert parse.chapter_nr("12") == "12"
    assert parse.chapter_nr("2, 3,10") == "02.03.10"
    assert parse.chapter_nr("") == ""


def test_parse_course_tree():
    course = parse.parse_course(COURSE)
    assert (course.slug, course.title) == ("demo", "Demo-Kurs")
    assert [c.folder for c in course.columns] == ["01 Zusammenfassung", "02 Altklausuren nach Termin"]
    chapters = [(col.slug, ch.nr, ch.level, ch.has_content) for col, ch in course.walk()]
    assert chapters == [("zusammenfassung", "01", 0, False), ("zusammenfassung", "01.01", 1, True),
                        ("zusammenfassung", "01.01.01", 2, True), ("altklausuren", "01.01", 0, True)]
    _, first = next((col, ch) for col, ch in course.walk() if ch.id == "c11")
    assert first.url == "https://ecoreps.de/courses/course/demo/zusammenfassung/c11"
    assert first.videos_duration == 567


def test_course_skeleton_keeps_only_needed_fields():
    skeleton = parse.course_skeleton(COURSE)
    assert "price" not in skeleton and "contact_mail" not in skeleton
    assert "sections" not in skeleton["columns"][1]["chapters"][0]
    assert parse.parse_course(skeleton) == parse.parse_course(COURSE)


def test_parse_chapter_parts_and_videos():
    course = parse.parse_course(COURSE)
    chapter = next(ch for _, ch in course.walk() if ch.id == "c11")
    parse.parse_chapter(CHAPTER, chapter)
    assert [p.id for p in chapter.parts] == ["s1", "s2", "s3"]
    assert all(p.kind == TEXT for p in chapter.parts)
    assert chapter.parts[0].image_url == IMG + "a1"
    assert [(v.vimeo_id, v.duration) for v in chapter.parts[0].videos] == [("1006954558", 341)]
    assert chapter.parts[1].videos == []
    assert chapter.changed_at == "2026-08-28T10:30:56.846Z"


def test_parse_exam_kinds_and_titles():
    chapter = next(ch for _, ch in parse.parse_course(COURSE).walk() if ch.id == "c2")
    parse.parse_chapter(EXAM, chapter)
    assert [p.kind for p in chapter.parts] == [TASK, SOLUTION, TASK, SOLUTION]
    assert chapter.parts[1].title == "Aufgabe 1, Lösung"
    assert chapter.parts[0].title == ""


def test_parse_rejects_unexpected_format():
    with pytest.raises(parse.FormatError):
        parse.parse_course({"columns": None})
    chapter = next(ch for _, ch in parse.parse_course(COURSE).walk() if ch.id == "c11")
    with pytest.raises(parse.FormatError):
        parse.parse_chapter({"_id": "c11"}, chapter)
    with pytest.raises(parse.FormatError):
        parse.parse_chapter({**CHAPTER, "_id": "anderes"}, chapter)


def test_parse_tolerates_missing_fields():
    chapter = next(ch for _, ch in parse.parse_course(COURSE).walk() if ch.id == "c11")
    parse.parse_chapter({"_id": "c11", "sections": [{"_id": "x", "type": "Neu", "videos": [{"url": "kaputt"}]}]},
                        chapter)
    part = chapter.parts[0]
    assert (part.kind, part.image_url, part.videos) == (TEXT, "", [])


def _rendered(data, chapter_id, **kwargs):
    chapter = next(ch for _, ch in parse.parse_course(COURSE).walk() if ch.id == chapter_id)
    parse.parse_chapter(data, chapter)
    return render.chapter_html("Demo-Kurs", "Zusammenfassung", chapter,
                               image_src=lambda p: f"bilder/{p.id}.png", **kwargs)


def test_duration_text():
    assert render.duration_text(341) == "5:41"
    assert render.duration_text(3725) == "1:02:05"
    assert render.duration_text(0) == ""


def test_render_chapter_layout():
    html = _rendered(CHAPTER, "c11")
    assert html.index("bilder/s1.png") < html.index("bilder/s2.png") < html.index("bilder/s3.png")
    # Videokarte direkt unter ihrem Abschnitt, ganze Karte ist ein Link auf die Kapitelseite
    s1 = html[html.index("bilder/s1.png"):html.index("bilder/s2.png")]
    assert 'class="video" href="https://ecoreps.de/courses/course/demo/zusammenfassung/c11"' in s1
    assert "5:41" in s1 and "Video 1" in s1
    assert "Video 2" in html and "2 Videos · 9:27" in html
    assert "01.01" in html and "Demo-Kurs · Zusammenfassung" in html
    # keine Adressen als sichtbarer Text, nur in Attributen
    visible = re.sub(r"<[^>]+>", " ", re.sub(r"<style>.*?</style>", "", html, flags=re.S))
    assert "http" not in visible and "vimeo" not in visible
    assert f"ecoreps-{render.TEMPLATE_VERSION}" in html


def test_render_qr_and_ecoreps_link():
    html = _rendered(CHAPTER, "c11", qr=lambda url: f"<svg data-url='{url}'></svg>")
    assert 'href="https://ecoreps.de/courses/course/' in html and "Video ansehen" in html
    assert "<svg data-url='https://ecoreps.de/courses/course/" in html


def test_render_local_video_keeps_qr_on_ecoreps():
    html = _rendered(CHAPTER, "c11", video_link=lambda v: f"http://127.0.0.1:47123/video/demo/{v.vimeo_id}?k=x",
                     qr=lambda url: f"<svg data-url='{url}'></svg>")
    assert 'href="http://127.0.0.1:47123/video/demo/1006954558?k=x"' in html and "Video öffnen" in html
    assert "<svg data-url='https://ecoreps.de/courses/course/" in html and "data-url='http://127" not in html


def test_sync_rerenders_when_video_arrives(library):
    client = FakeClient()
    pipeline.sync_course("demo", client)  # Videos aus: Karte auf ecoreps
    assert "127.0.0.1" not in client.pdf_inputs[0][0]
    store.save_settings({"videos": True})
    again = FakeClient()
    result = pipeline.sync_course("demo", again, downloader=_fake_downloader([]))
    assert len(result["videos"]) == 2 and again.calls["pdf"] == 1
    assert "http://127.0.0.1:47123/video/demo/" in again.pdf_inputs[0][0]


def test_render_solutions_at_end():
    inline = _rendered(EXAM, "c2")
    assert inline.index("t1.png") < inline.index("l1.png") < inline.index("t2.png")
    assert 'class="solutions"' not in inline
    end = _rendered(EXAM, "c2", solutions=render.SOLUTIONS_END)
    assert end.index("t2.png") < end.index('class="solutions"') < end.index("l1.png") < end.index("l2.png")
    assert "Aufgabe 1, Lösung" in end and ">Aufgabe</span>" in end
    with pytest.raises(ValueError):
        _rendered(EXAM, "c2", solutions="irgendwo")


def test_render_escapes_text():
    data = {**CHAPTER, "sections": [section("s1", title="<b>x</b> & y")]}
    html = _rendered(data, "c11")
    assert "&lt;b&gt;x&lt;/b&gt; &amp; y" in html and "<b>x</b>" not in html


def test_store_paths_live_in_data_folder():
    assert store.course_file("demo") == core.APP_DIR / "ecoreps/demo/course.json"
    assert store.chapter_file("demo", "c11").name == "c11.json"
    image = store.image_file("demo", IMG + "a1")
    assert image.parent == core.APP_DIR / "ecoreps/demo/images" and re.fullmatch(r"[0-9a-f]{64}\.png", image.name)
    for bad in ("../x", "", "a/b"):
        with pytest.raises(store.StoreError):
            store.course_file(bad)
    with pytest.raises(store.StoreError):
        store.chapter_file("demo", "../../etc")


def test_store_raw_roundtrip_and_course_mapping():
    store.save_raw(store.chapter_file("demo", "c11"), CHAPTER)
    assert store.load_raw(store.chapter_file("demo", "c11")) == CHAPTER
    assert store.load_raw(store.chapter_file("demo", "fehlt")) is None
    assert store.set_course_folder("demo", "Finanzmanagement / FIMA") == "Finanzmanagement - FIMA"
    assert store.course_folders() == {"demo": "Finanzmanagement - FIMA"}


def test_pdf_relative_names():
    assert store.pdf_relative("01 Zusammenfassung", "01.01", "Zahlungsströme") == \
        "ecoreps/01 Zusammenfassung/01.01 Zahlungsströme.pdf"
    assert store.pdf_relative("02 A/B", "", "Was: ist das?") == "ecoreps/02 A-B/Was- ist das?.pdf"


def test_write_library_file():
    relative = store.pdf_relative("01 Zusammenfassung", "01.01", "Zahlungsströme")
    assert store.write_library_file("FIMA", relative, b"%PDF-1") == f"FIMA/{relative}"
    path = core.MIRROR_DIR / "FIMA" / relative
    assert path.read_bytes() == b"%PDF-1"
    assert store.write_library_file("FIMA", relative, b"%PDF-1") is None  # unverändert: nicht neu schreiben
    assert store.write_library_file("FIMA", relative, b"%PDF-2") == f"FIMA/{relative}"
    assert path.read_bytes() == b"%PDF-2"
    assert not [p for p in path.parent.iterdir() if p.name.startswith(".")]


@pytest.mark.parametrize("course, relative", [
    ("FIMA", "anderswo/x.pdf"),
    ("FIMA", "ecoreps/../../x.pdf"),
    ("FIMA", "ecoreps/.versteckt.pdf"),
    ("../FIMA", "ecoreps/x.pdf"),
    ("", "ecoreps/x.pdf"),
])
def test_write_library_file_stays_in_course(course, relative):
    with pytest.raises(store.StoreError):
        store.write_library_file(course, relative, b"x")


# --- Schritt B: Abgleich, Hintergrundaufgaben, API ---------------------------------

import time  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from ecoreps import fetch, jobs, pipeline  # noqa: E402

AUTH = {"x-app-token": "test-token"}


class FakeClient:
    """Attrappe für fetch.Client: liefert die künstlichen Antworten und zählt Abrufe."""

    def __init__(self, course=COURSE, chapters=None):
        self.course_data = course
        self.chapters = chapters if chapters is not None else {"c11": CHAPTER, "c111": {"_id": "c111", "sections": []},
                                                                "c2": EXAM}
        self.calls = {"chapter": 0, "image": 0, "pdf": 0}
        self.pdf_inputs = []

    def course(self):
        return self.course_data

    def chapter(self, chapter_id):
        self.calls["chapter"] += 1
        return self.chapters[chapter_id]

    def image(self, url):
        self.calls["image"] += 1
        return b"\x89PNG" + url.encode()

    def pdf(self, html_file, footer):
        self.calls["pdf"] += 1
        html = html_file.read_text(encoding="utf-8")
        for src in re.findall(r'<img src="([^"]+)"', html):
            assert (html_file.parent / src).is_file()  # Bilder relativ zur HTML-Datei erreichbar
        self.pdf_inputs.append((html, footer))
        return b"%PDF-" + html.encode()


def test_qr_svg_scales():
    svg = pipeline.qr_svg("https://ecoreps.de/courses/course/demo/x/c11")
    assert svg.startswith("<svg") and "viewBox" in svg and "width=" not in svg.split(">")[0]


def test_image_suffix():
    assert pipeline.image_suffix(IMG + "abc.webp") == ".webp"
    assert pipeline.image_suffix(IMG + "abc") == ".png"
    assert pipeline.image_suffix(IMG + "abc.exe") == ".png"


def test_sync_course_needs_folder():
    with pytest.raises(store.StoreError):
        pipeline.sync_course("demo", FakeClient())


def test_sync_course_writes_pdfs_and_skips_unchanged():
    store.set_course_folder("demo", "FIMA")
    client = FakeClient()
    result = pipeline.sync_course("demo", client)
    assert result["kapitel"] == 3 and result["fehler"] == []
    assert sorted(result["neu"]) == [
        "FIMA/ecoreps/01 Zusammenfassung/01 Grundlagen/01.01 Zahlungsströme.pdf",
        "FIMA/ecoreps/02 Altklausuren nach Termin/01.01 Aufgabe 1.pdf",
    ]
    assert client.calls == {"chapter": 3, "image": 7, "pdf": 2}
    html, footer = client.pdf_inputs[0]
    assert footer == "Demo-Kurs · 01.01 Zahlungsströme" and "viewBox" in html
    # Rohdaten und reduzierte Kursstruktur liegen im Datenordner, nicht im Spiegel
    assert store.load_raw(store.chapter_file("demo", "c11")) == CHAPTER
    assert "price" not in store.load_raw(store.course_file("demo"))
    assert not list(store.tech_dir().glob("demo/.satz-*"))

    again = FakeClient()
    result = pipeline.sync_course("demo", again)
    assert result["neu"] == [] and result["unveraendert"] == 2
    assert again.calls == {"chapter": 3, "image": 0, "pdf": 0}  # ohne Änderungsstand: Kapitel neu holen


def test_sync_course_refetches_only_changed_chapters():
    store.set_course_folder("demo", "FIMA")
    course = json.loads(json.dumps(COURSE))
    course["columns"][0]["chapters"][0]["subchapters"][0]["updatedAt"] = "2026-01-01"
    course["columns"][1]["chapters"][0]["updatedAt"] = "2026-01-01"
    pipeline.sync_course("demo", FakeClient(course=course))
    client = FakeClient(course=course)
    pipeline.sync_course("demo", client)
    assert client.calls["chapter"] == 1  # nur c111 ohne Änderungsstand
    course["columns"][1]["chapters"][0]["updatedAt"] = "2026-02-01"
    changed = {**EXAM, "sections": EXAM["sections"][:2]}
    client = FakeClient(course=course, chapters={"c11": CHAPTER, "c111": {"_id": "c111", "sections": []},
                                                 "c2": changed})
    result = pipeline.sync_course("demo", client)
    assert result["neu"] == ["FIMA/ecoreps/02 Altklausuren nach Termin/01.01 Aufgabe 1.pdf"]
    assert client.calls["pdf"] == 1


def test_sync_course_setting_change_resets_pdf():
    store.set_course_folder("demo", "FIMA")
    pipeline.sync_course("demo", FakeClient())
    store.save_settings({"loesungen": "ende"})
    client = FakeClient()
    result = pipeline.sync_course("demo", client)
    assert client.calls["pdf"] == 1  # nur das Kapitel mit Lösungen wird neu gesetzt (Mac-Test 16.12.)
    assert result["neu"] == ["FIMA/ecoreps/02 Altklausuren nach Termin/01.01 Aufgabe 1.pdf"]
    assert 'class="solutions"' in client.pdf_inputs[0][0]


def test_sync_course_continues_after_chapter_error():
    store.set_course_folder("demo", "FIMA")
    client = FakeClient(chapters={"c11": {"_id": "c11"}, "c111": {"_id": "c111", "sections": []}, "c2": EXAM})
    result = pipeline.sync_course("demo", client)
    assert len(result["neu"]) == 1 and result["fehler"][0].startswith("01.01 Zahlungsströme:")


def test_sync_course_stops_on_login_required():
    store.set_course_folder("demo", "FIMA")
    client = FakeClient()

    def expired(_chapter_id):
        raise fetch.LoginRequired()

    client.chapter = expired
    with pytest.raises(fetch.LoginRequired):
        pipeline.sync_course("demo", client)


def test_settings_and_slug_input():
    assert store.load_settings() == {**store.SETTINGS, "loesungen": "inline", "abschrift": False}
    assert store.save_settings({"loesungen": "ende", "fremd": 1}) == {**store.SETTINGS, "loesungen": "ende"}
    assert store.slug_from_input("https://ecoreps.de/courses/course/fima/zusammenfassung-neu/abc") == "fima"
    assert store.slug_from_input(" fima ") == "fima"
    with pytest.raises(store.StoreError):
        store.slug_from_input("https://example.com/../x")


def test_remove_course_keeps_pdfs():
    store.set_course_folder("demo", "FIMA")
    pipeline.sync_course("demo", FakeClient())
    store.remove_course("demo")
    assert store.course_folders() == {} and not (store.tech_dir() / "demo").exists()
    assert list((core.MIRROR_DIR / "FIMA/ecoreps").rglob("*.pdf"))


def _wait_for_job():
    for _ in range(200):
        if not jobs.running():
            return
        time.sleep(0.01)
    raise AssertionError("ecoreps-Aufgabe endet nicht")


def test_job_sync_runs_in_background(monkeypatch):
    store.set_course_folder("demo", "FIMA")
    fake = FakeClient()

    class Context:
        def __init__(self, slug):
            assert slug == "demo"

        def __enter__(self):
            return fake

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(fetch, "Client", Context)
    done = []
    assert jobs.start_sync("demo", on_done=lambda: done.append(1))
    _wait_for_job()
    state = jobs.status()
    assert state["aufgabe"]["fehler"] is None and len(state["aufgabe"]["ergebnis"]["neu"]) == 2
    assert state["kurse"][0]["letzter"]["neu"] == 2 and done == [1]


def test_job_reports_login_required(monkeypatch):
    store.set_course_folder("demo", "FIMA")

    class Expired:
        def __init__(self, slug):
            pass

        def __enter__(self):
            raise fetch.LoginRequired()

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(fetch, "Client", Expired)
    assert jobs.start_sync("demo")
    _wait_for_job()
    assert jobs.status()["aufgabe"]["anmelden"] is True


def test_client_requires_profile():
    with pytest.raises(fetch.LoginRequired):
        fetch.Client("demo").__enter__()


@pytest.fixture
def api_client():
    from app import app

    core.save_config({"uni_id": "demo", "target_dir": "", "courses": {}})
    return TestClient(app)


def test_api_ecoreps(api_client):
    assert api_client.get("/api/ecoreps").status_code == 403
    status = api_client.get("/api/ecoreps", headers=AUTH).json()
    assert status["kurse"] == [] and status["demo"] is True
    assert status["einstellungen"] == {**store.SETTINGS, "loesungen": "inline", "abschrift": False}

    added = api_client.post("/api/ecoreps/kurse", headers=AUTH,
                            json={"kurs": "https://ecoreps.de/courses/course/fima", "ordner": "FIMA"})
    assert added.json() == {"kurs": "fima", "ordner": "FIMA"}
    assert api_client.post("/api/ecoreps/kurse", headers=AUTH, json={"kurs": "fima"}).status_code == 400
    assert api_client.post("/api/ecoreps/kurse", headers=AUTH, json={"kurs": "../x", "ordner": "A"}).status_code == 400
    assert api_client.get("/api/ecoreps", headers=AUTH).json()["kurse"][0]["ordner"] == "FIMA"

    settings = api_client.patch("/api/ecoreps/einstellungen", headers=AUTH, json={"loesungen": "ende"})
    assert settings.json() == {**store.SETTINGS, "loesungen": "ende", "abschrift": False}
    assert api_client.patch("/api/ecoreps/einstellungen", headers=AUTH, json={"loesungen": "x"}).status_code == 422

    # Demo-Modus (Tests): kein Browser, kein Abruf
    assert api_client.post("/api/ecoreps/anmelden", headers=AUTH, json={"kurs": "fima"}).status_code == 400
    assert api_client.post("/api/ecoreps/abgleich", headers=AUTH, json={"kurs": "fima"}).status_code == 400
    assert api_client.post("/api/ecoreps/stopp", headers=AUTH).json() == {"ok": True}

    assert api_client.delete("/api/ecoreps/kurse/fima", headers=AUTH).json() == {"ok": True}
    assert api_client.get("/api/ecoreps", headers=AUTH).json()["kurse"] == []


# --- Schritt C: Abschrift durch Claude ---------------------------------------------

import markdown_docs  # noqa: E402
from ecoreps import transcribe  # noqa: E402


def _images(n=2):
    folder = store.tech_dir() / "demo" / "images"
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(n):
        path = folder / f"bild{i}.png"
        path.write_bytes(b"\x89PNG")
        paths.append(path)
    return paths


def test_transcribe_caches_per_image():
    images = _images()
    calls = []

    def runner(prompt, system, model, schema=None, read_dirs=None, max_turns=1):
        calls.append((prompt, model, read_dirs, max_turns))
        names = re.findall(r"- (\S+\.png)", prompt)
        return {"output": {"abschriften": [{"datei": n, "markdown": f"Text {n} $x^2$"} for n in names]}}

    result = transcribe.transcribe(images, "claude-opus-5-5", runner=runner)
    assert result == {images[0]: "Text bild0.png $x^2$\n", images[1]: "Text bild1.png $x^2$\n"}
    assert calls[0][1] == "claude-opus-5-5" and calls[0][2] == [images[0].parent] and calls[0][3] == 5
    assert transcribe.text_file(images[0]) == store.tech_dir() / "demo/text/bild0.md"
    assert transcribe.transcribe(images, "m", runner=runner) == result and len(calls) == 1  # aus dem Speicher


def test_transcribe_reports_missing_and_errors():
    images = _images()

    def partial(prompt, *a, **k):
        return {"output": {"abschriften": [{"datei": "bild0.png", "markdown": "nur eins"}, {"datei": "fremd.png",
                                                                                           "markdown": "x"}]}}

    with pytest.raises(transcribe.TranscribeError, match="1 Bild"):
        transcribe.transcribe(images, "m", runner=partial)
    assert transcribe.cached(images[0]) == "nur eins\n" and transcribe.cached(images[1]) is None

    def logged_out(*a, **k):
        raise transcribe.claude_cli.CLIError("Claude ist nicht angemeldet (Einstellungen › KI › Bei Claude anmelden)")

    with pytest.raises(transcribe.TranscribeError) as error:
        transcribe.transcribe(images, "m", runner=logged_out)
    assert transcribe.needs_login(error.value)


def test_chapter_markdown():
    chapter = next(ch for _, ch in parse.parse_course(COURSE).walk() if ch.id == "c2")
    parse.parse_chapter(EXAM, chapter)
    texts = {"t1": "Aufgabe 1 (8 Punkte)", "l1": "$K_0$"}
    md = transcribe.chapter_markdown("Demo-Kurs", "Altklausuren", chapter, texts)
    assert md.startswith("# 01.01 Aufgabe 1\n\nQuelle: ecoreps · Demo-Kurs · Altklausuren · https://ecoreps.de/")
    assert "## Aufgabe\n\nAufgabe 1 (8 Punkte)" in md and "## Lösung · Aufgabe 1, Lösung\n\n$K_0$" in md
    assert "[Abschnitt noch nicht abgeschrieben]" in md


def test_render_text_layer():
    html = _rendered(CHAPTER, "c11", texts={"s1": "Zahlungsströme <wichtig> $t=0$"})
    assert '<div class="abschrift">Zahlungsströme &lt;wichtig&gt; $t=0$</div>' in html
    assert html.count('class="abschrift"') == 1


def _fake_transcriber(calls):
    def run(images, model):
        calls.append([p.name for p in images])
        done = {}
        for path in images:
            transcribe.text_file(path).parent.mkdir(parents=True, exist_ok=True)
            transcribe.text_file(path).write_text(f"Abschrift {path.name}\n", encoding="utf-8")
            done[path] = f"Abschrift {path.name}\n"
        return done
    return run


def test_sync_with_transcription_writes_text_layer_and_markdown():
    store.set_course_folder("demo", "FIMA")
    pipeline.sync_course("demo", FakeClient())  # erst ohne Abschrift
    calls = []
    client = FakeClient()
    result = pipeline.sync_course("demo", client, transcriber=_fake_transcriber(calls))
    assert result["abgeschrieben"] == 7 and len(calls) == 2 and client.calls["image"] == 0
    assert len(result["neu"]) == 2 and all('class="abschrift"' in html for html, _ in client.pdf_inputs)
    relative = "FIMA/ecoreps/01 Zusammenfassung/01 Grundlagen/01.01 Zahlungsströme.pdf"
    head = markdown_docs.read_header(markdown_docs.md_path(relative))
    assert head["art"] == "claude" and head["hash"] == pipeline.ai.file_hash(core.MIRROR_DIR / relative)
    md = markdown_docs.md_path(relative).read_text(encoding="utf-8")
    assert "Abschrift " in md and "▶ Video 1 (5:41)" in md
    # nochmal: nichts neu abzuschreiben, nichts neu zu setzen
    calls.clear()
    again = FakeClient()
    result = pipeline.sync_course("demo", again, transcriber=_fake_transcriber(calls))
    assert calls == [] and result["abgeschrieben"] == 0 and again.calls["pdf"] == 0


def test_sync_transcription_error_keeps_pdf_and_aborts_on_login():
    store.set_course_folder("demo", "FIMA")

    def broken(images, model):
        raise transcribe.TranscribeError("Claude: überlastet")

    result = pipeline.sync_course("demo", FakeClient(), transcriber=broken)
    assert len(result["neu"]) == 2 and len(result["fehler"]) == 2
    assert "Abschrift: Claude: überlastet" in result["fehler"][0]

    def logged_out(images, model):
        raise transcribe.TranscribeError("Claude ist nicht angemeldet")

    with pytest.raises(transcribe.AbortError):
        pipeline.sync_course("demo", FakeClient(), transcriber=logged_out)


def test_sync_requires_claude_when_enabled(monkeypatch):
    store.set_course_folder("demo", "FIMA")
    store.save_settings({"abschrift": True})
    monkeypatch.setattr(transcribe, "ready", lambda: False)
    with pytest.raises(transcribe.TranscribeError, match="anmelden"):
        pipeline.sync_course("demo", FakeClient())


def test_api_ecoreps_transcription_setting(api_client):
    answer = api_client.patch("/api/ecoreps/einstellungen", headers=AUTH, json={"abschrift": True})
    assert answer.json() == {**store.SETTINGS, "loesungen": "inline", "abschrift": True}


# --- Schritt D: Videos ---------------------------------------------------------------

from ecoreps import videos  # noqa: E402

DUP = {"_id": "c2", "title": "Aufgabe 1", "sections": [  # verweist auf ein Video aus c11 und hat ein eigenes
    section("t1", "AdminsOnly", image="t1", videos=[("1006954558", 341)]),
    section("l1", "ExamSolution", image="l1", videos=[("2000000001", 90)]),
]}


def _fake_downloader(calls, fail=()):
    def download(vimeo_id, referer, stem, stop):
        calls.append((vimeo_id, referer))
        if vimeo_id in fail:
            raise RuntimeError("HTTP Error 403: Forbidden")
        path = stem.with_suffix(".mp4")
        path.write_bytes(b"mp4" * 100)
        return path
    return download


@pytest.fixture
def library(tmp_path):
    target = tmp_path / "Bibliothek"
    core.save_config({**core.load_config(), "target_dir": str(target)})
    store.set_course_folder("demo", "FIMA")
    return target / "FIMA" / "ecoreps"


def test_videos_plan_numbers_and_deduplicates():
    course = parse.parse_course(COURSE)
    entries = {ch.id: (col, ch, parents) for col, ch, parents in course.walk_paths()}
    for cid, raw in (("c11", CHAPTER), ("c2", DUP)):
        parse.parse_chapter(raw, entries[cid][1])
    jobs = videos.plan(course, [entries["c11"], entries["c2"]])
    assert [j["relative"] for j in jobs] == [
        "Videos/01 Zusammenfassung/01 Grundlagen/01.01 Zahlungsströme · Video 1.mp4",
        "Videos/01 Zusammenfassung/01 Grundlagen/01.01 Zahlungsströme · Video 2.mp4",
        "Videos/02 Altklausuren nach Termin/01.01 Aufgabe 1 · Video 2.mp4",  # Video 1 kam schon in c11 vor
    ]
    assert jobs[0]["referer"] == entries["c11"][1].url
    assert videos.plan(course, [entries["c11"], entries["c2"]], {"Zusammenfassung"})[0]["vimeo_id"] == "1006954558"


def test_sync_downloads_videos_into_library_not_mirror(library):
    store.save_settings({"videos": True})
    calls = []
    client = FakeClient(chapters={"c11": CHAPTER, "c111": {"_id": "c111", "sections": []}, "c2": DUP})
    result = pipeline.sync_course("demo", client, downloader=_fake_downloader(calls))
    assert len(result["neu"]) == 2 and len(result["videos"]) == 3 and result["fehler"] == []
    video = library / "Videos/01 Zusammenfassung/01 Grundlagen/01.01 Zahlungsströme · Video 1.mp4"
    assert video.is_file()
    html = next(h for h, footer in client.pdf_inputs if "Zahlungsströme" in footer)
    assert f'href="{links.video_link("demo", "1006954558")}"' in html and "Video öffnen" in html  # Karte lokal
    assert videos.video_path("studyhub://video/demo/1006954558") == video.resolve()
    assert not list(core.MIRROR_DIR.rglob("*.mp4"))  # nie im Spiegel, also nie an GoodNotes
    assert not (store.tech_dir() / "demo" / "video-tmp").exists()
    assert store.load_video_index("demo")["2000000001"]["bytes"] == 300
    # zweiter Lauf: nichts neu laden, auch nicht, wenn eine Datei gelöscht wurde
    (library / result["videos"][0]).unlink()
    calls.clear()
    again = pipeline.sync_course("demo", FakeClient(chapters=client.chapters), downloader=_fake_downloader(calls))
    assert calls == [] and again["videos"] == [] and again["videos_vorhanden"] == 3


def test_sync_videos_errors_settings_and_guards(library, monkeypatch):
    client = FakeClient()
    calls = []
    assert pipeline.sync_course("demo", client, downloader=_fake_downloader(calls))["videos"] == []
    assert calls == []  # Standard: Videos aus
    store.save_settings({"videos": True})
    store.set_video_column("demo", "Zusammenfassung", False)
    assert pipeline.sync_course("demo", FakeClient(), downloader=_fake_downloader(calls))["videos"] == []
    assert calls == []  # Bereich abgewählt
    store.set_video_column("demo", "Zusammenfassung", True)
    assert store.load_settings()["videos_aus"] == {}
    result = pipeline.sync_course("demo", FakeClient(), downloader=_fake_downloader(calls, fail={"1006954558"}))
    assert len(result["videos"]) == 1 and "403" in result["fehler"][0]
    # ein vorhandenes Video gleichen Namens bleibt stehen
    target = library / "Videos/01 Zusammenfassung/01 Grundlagen/01.01 Zahlungsströme · Video 1.mp4"
    target.write_bytes(b"eigenes")
    result = pipeline.sync_course("demo", FakeClient(), downloader=_fake_downloader(calls))
    assert result["videos"] == ["Videos/01 Zusammenfassung/01 Grundlagen/01.01 Zahlungsströme · Video 1 (2).mp4"]
    assert target.read_bytes() == b"eigenes"
    # zu wenig Platz: anhalten, PDFs bleiben unberührt
    store.save_video_index("demo", {})
    monkeypatch.setattr(videos, "MIN_FREE", 10**18)
    result = pipeline.sync_course("demo", FakeClient(), downloader=_fake_downloader(calls))
    assert result["videos"] == [] and "5 GB" in result["fehler"][0]


def test_sync_videos_need_target_dir():
    core.save_config({**core.load_config(), "target_dir": ""})
    store.set_course_folder("demo", "FIMA")
    store.save_settings({"videos": True})
    result = pipeline.sync_course("demo", FakeClient(), downloader=_fake_downloader([]))
    assert len(result["neu"]) == 2 and "Zielordner" in result["fehler"][0]


def test_place_video_stays_in_folder(library, tmp_path):
    source = tmp_path / "x.mp4"
    source.write_bytes(b"1")
    for bad in ("../x.mp4", "Videos/../../x.mp4", "PDFs/x.mp4", "Videos/.versteckt/x.mp4"):
        with pytest.raises(store.StoreError):
            store.place_video("FIMA", bad, source)
    with pytest.raises(store.StoreError):
        store.place_video("../FIMA", "Videos/x.mp4", source)


def test_api_ecoreps_video_settings(api_client):
    api_client.post("/api/ecoreps/kurse", headers=AUTH, json={"kurs": "demo", "ordner": "FIMA"})
    store.save_raw(store.course_file("demo"), parse.course_skeleton(COURSE))
    assert api_client.patch("/api/ecoreps/einstellungen", headers=AUTH, json={"videos": True}).json()["videos"]
    answer = api_client.patch("/api/ecoreps/kurse/demo/videos", headers=AUTH,
                              json={"bereich": "Altklausuren nach Termin", "videos": False})
    assert answer.json()["videos_aus"] == {"demo": ["Altklausuren nach Termin"]}
    course = api_client.get("/api/ecoreps", headers=AUTH).json()["kurse"][0]
    assert course["bereiche"] == [{"titel": "Zusammenfassung", "videos": True},
                                  {"titel": "Altklausuren nach Termin", "videos": False}]
    assert course["videos"] == {"anzahl": 0, "bytes": 0}
    assert api_client.patch("/api/ecoreps/kurse/demo/videos", json={"bereich": "x", "videos": True}).status_code == 403


def test_video_url_opens_only_known_videos(library, platform_calls):
    store.save_settings({"videos": True})
    pipeline.sync_course("demo", FakeClient(), downloader=_fake_downloader([]))
    url = videos.video_url("demo", "1006954759")
    videos.open_video_url(url)
    assert platform_calls[-1] == ("play_video", str(videos.video_path(url)))
    for bad in ("studyhub://video/demo/999", "studyhub://video/../1006954759", "studyhub://andere/demo/1",
                "file:///etc/passwd", "studyhub://video/fremd/1006954759"):
        with pytest.raises(store.StoreError):
            videos.video_path(bad)
    videos.open_video_url("studyhub://video/demo/999")
    assert platform_calls[-1][0] == "alert" and "nicht geladen" in platform_calls[-1][2]
    videos.video_path(url).unlink()  # gelöscht: Hinweis statt Absturz
    videos.open_video_url(url)
    assert platform_calls[-1][0] == "alert" and "nicht gefunden" in platform_calls[-1][2]


# --- Kursseite (HTML mit aufklappbaren Videos) ---------------------------------------------------------

from ecoreps import links, site  # noqa: E402


def test_site_file_with_videos_solutions_and_text(library):
    store.save_settings({"videos": True})
    pipeline.sync_course("demo", FakeClient(), downloader=_fake_downloader([]))
    image = next((store.tech_dir() / "demo" / "images").glob("*"))
    transcribe.text_file(image).parent.mkdir(parents=True, exist_ok=True)
    transcribe.text_file(image).write_text("Barwert <K0>", encoding="utf-8")
    assert site.write_site("demo", "FIMA") == "ecoreps/Kursseite.html"
    html = (library / "Kursseite.html").read_text(encoding="utf-8")
    assert '<a href="#k-c11"' in html and 'id="k-c11"' in html and 'id="k-c2"' in html
    assert '<details class="video" id="v-1006954558">' in html  # aufklappbar, auf der Seite
    src = re.search(r'id="v-1006954558".*?<video [^>]*src="([^"]+)"', html).group(1)
    assert src.startswith("Videos/") and (library / urllib.parse.unquote(src)).is_file()  # relativ, offline
    for img in re.findall(r'<img [^>]*src="([^"]+)"', html):
        assert img.startswith("Kursseite-Bilder/") and (library / img).is_file()
    assert '<details class="loesung"><summary>Aufgabe 1, Lösung</summary>' in html
    assert "Barwert &lt;K0&gt;" in html  # Abschrift aufklappbar, maskiert
    assert "ecoreps.de" not in html.split("<main>")[1].split("Video")[0]  # kein Seitenrest vor dem ersten Video
    assert not list(core.MIRROR_DIR.rglob("Kursseite*"))  # nie im Spiegel, also nie aufs Tablet


def test_site_without_videos_links_ecoreps_and_marks_missing(library):
    pipeline.sync_course("demo", FakeClient(chapters={"c11": CHAPTER, "c111": {"_id": "c111", "sections": []},
                                                      "c2": EXAM}))
    (store.chapter_file("demo", "c2")).unlink()
    html = site.page_html("demo", lambda p: f"bild/{p.name}", lambda v: None)
    assert '<div id="v-1006954558"><a class="extern" href="https://ecoreps.de/courses/course/' in html
    assert '<a class="leer" href="#k-c2"' in html and "Noch nicht abgeglichen" in html


def test_sync_writes_site_and_tolerates_missing_target():
    store.set_course_folder("demo", "FIMA")
    result = pipeline.sync_course("demo", FakeClient())  # ohne Zielordner: PDFs ja, Kursseite nein
    assert result["kursseite"] is None and result["fehler"] == [] and len(result["neu"]) == 2
    with pytest.raises(store.StoreError):
        site.page_html("leer", str, lambda v: None)


def test_link_service_modes_key_and_media(library, platform_calls):
    store.save_settings({"videos": True})
    pipeline.sync_course("demo", FakeClient(), downloader=_fake_downloader([]))
    shown = []
    client = TestClient(links.create_app(lambda folder, vimeo: shown.append((folder, vimeo)) or True))
    link = links.video_link("demo", "1006954558").removeprefix("http://127.0.0.1:47123")
    key = link.split("?k=")[1]
    assert client.get("/video/demo/1006954558?k=falsch").status_code == 403
    assert client.get("/kurs/demo").status_code == 403
    assert client.get("/video/demo/999?k=" + key).status_code == 404  # nicht geladen
    # Standard: Kursseite im Browser, Video aufgeklappt
    answer = client.get(link, follow_redirects=False)
    assert answer.status_code == 302 and answer.headers["location"] == f"/kurs/demo?k={key}#v-1006954558"
    page = client.get(f"/kurs/demo?k={key}").text
    video_src = re.search(r'id="v-1006954558".*?<video [^>]*src="([^"]+)"', page).group(1).replace("&amp;", "&")
    assert client.get(video_src, headers={"range": "bytes=0-9"}).status_code == 206  # Spulen geht
    image_src = re.search(r'<img [^>]*src="([^"]+)"', page).group(1).replace("&amp;", "&")
    assert client.get(image_src).content.startswith(b"\x89PNG")
    assert client.get(f"/medien/demo/bild/..%2Fcourse.json?k={key}").status_code == 404
    # StudyHub-Tab
    store.save_settings({"videolink": "studyhub"})
    assert "In StudyHub geöffnet" in client.get(link).text and shown == [("FIMA", "1006954558")]
    # nur das Video
    store.save_settings({"videolink": "video"})
    assert "Video geöffnet" in client.get(link).text and platform_calls[-1][0] == "play_video"
    assert links.link_key() == key  # fester Schlüssel: alte PDFs bleiben gültig


def test_feature_tab_page_media_and_overview(library, api_client, platform_calls):
    import features
    from features import ecoreps as feature

    core.save_config({**core.load_config(), "target_dir": str(library.parents[1])})
    store.save_settings({"videos": True})
    pipeline.sync_course("demo", FakeClient(), downloader=_fake_downloader([]))
    assert api_client.get("/api/ecoreps/seite/demo", headers=AUTH).status_code == 404  # Baustein ab Werk aus
    core.save_config({**core.load_config(), "features": {"ecoreps": {"enabled": True}}})
    assert api_client.get("/api/ecoreps/seite/demo").status_code == 403  # ohne Sitzungs-Token
    assert api_client.get("/api/ecoreps/seite/fremd", headers=AUTH).status_code == 404
    page = api_client.get("/api/ecoreps/seite/demo", headers=AUTH).text
    assert '<details class="video" id="v-1006954558">' in page
    video_src = re.search(r'id="v-1006954558".*?<video [^>]*src="([^"]+)"', page).group(1).replace("&amp;", "&")
    assert video_src.startswith("/api/ecoreps/medien/demo/video/1006954558?t=")
    assert api_client.get(video_src, headers={"range": "bytes=0-9"}).status_code == 206
    image_src = re.search(r'<img [^>]*src="([^"]+)"', page).group(1).replace("&amp;", "&")
    assert api_client.get(image_src).status_code == 200
    assert api_client.get("/api/ecoreps/medien/demo/bild/course.json", headers=AUTH).status_code == 404
    view = features.CourseView(name="FIMA", files=[], ai_entries={})
    entry = feature.overview(None, view)
    assert entry["kurs"] == "demo"
    assert [(v["id"], v["bereich"]) for v in entry["videos"]] == [
        ("1006954558", "01 Zusammenfassung › 01 Grundlagen"), ("1006954759", "01 Zusammenfassung › 01 Grundlagen")]
    # QuickTime: Knopf in der Seite und Zeile in der Oberfläche
    player = re.search(r'data-player="([^"]+)"', page).group(1).replace("&amp;", "&")
    assert api_client.post(player).status_code == 200
    assert platform_calls[-1] == ("play_video", str(site.local_video("demo", "1006954558")))
    assert api_client.post("/api/ecoreps/medien/demo/video/1006954558/oeffnen").status_code == 403
    assert api_client.post("/api/ecoreps/medien/demo/video/999/oeffnen", headers=AUTH).status_code == 404
    # Im Browser öffnen: die Datei entsteht bei Bedarf und braucht StudyHub nicht
    (library / "Kursseite.html").unlink()
    opened = api_client.post("/api/ecoreps/seite/demo/browser", headers=AUTH).json()
    assert opened["datei"] == "FIMA/ecoreps/Kursseite.html"
    assert platform_calls[-1] == ("open_url", (library / "Kursseite.html").resolve().as_uri())
    offline = (library / "Kursseite.html").read_text(encoding="utf-8")
    assert "/api/" not in offline and 'data-player="' not in offline
    site.local_video("demo", "1006954759").unlink()  # gelöschte Videos verschwinden aus der Liste
    assert [v["id"] for v in feature.overview(None, view)["videos"]] == ["1006954558"]
    assert feature.overview(None, features.CourseView(name="Andere", files=[], ai_entries={})) == {}


def _page_state(html):
    return json.loads(re.search(r"const STAND = (\{.*?\});", html).group(1))


def test_progress_is_saved_and_shown(library, api_client):
    core.save_config({**core.load_config(), "target_dir": str(library.parents[1]),
                      "features": {"ecoreps": {"enabled": True}}})
    pipeline.sync_course("demo", FakeClient())
    page = api_client.get("/api/ecoreps/seite/demo", headers=AUTH).text
    assert 'class="haken" data-fertig="c11"' in page and 'class="fertig" data-fertig="c11"' in page
    assert page.count('data-um="1"') == page.count('data-um="-1"') >= 2  # Weiter und Zurück je Kapitel
    assert '<details open data-gruppe="b-1">' in page  # Bereiche und Themen einklappbar
    state = _page_state(page)
    assert state["done"] == [] and state["zu"] == []
    assert api_client.post(state["src"] + "&art=erledigt&id=c11&an=true").json()["erledigt"] == ["c11"]
    api_client.post(state["src"] + "&art=zu&id=b-1&an=true")
    for bad in ("art=fremd&id=c11&an=true", "art=erledigt&id=../x&an=true"):
        assert api_client.post(state["src"] + "&" + bad).status_code == 400
    assert api_client.post("/api/ecoreps/seite/demo/stand?art=erledigt&id=c11&an=true").status_code == 403
    pipeline.sync_course("demo", FakeClient())  # ein neuer Abgleich behält den Lernstand
    state = _page_state(api_client.get("/api/ecoreps/seite/demo", headers=AUTH).text)
    assert state["done"] == ["c11"] and state["zu"] == ["b-1"]
    offline = _page_state((library / "Kursseite.html").read_text(encoding="utf-8"))
    assert offline == {"src": None, "key": "ecodl:demo:", "done": ["c11"], "zu": ["b-1"]}
    # Kursseite des Linkdienstes: gleicher Stand, Speichern nur mit Schlüssel
    service = TestClient(links.create_app())
    key = links.video_link("demo", "1").split("?k=")[1]
    state = _page_state(service.get(f"/kurs/demo?k={key}").text)
    assert service.post(state["src"] + "&art=erledigt&id=c11&an=false").json()["erledigt"] == []
    assert service.post("/kurs/demo/stand?art=erledigt&id=c11&an=true").status_code == 403


def test_browser_page_needs_target_dir(api_client):
    core.save_config({**core.load_config(), "features": {"ecoreps": {"enabled": True}}})
    store.set_course_folder("demo", "FIMA")
    pipeline.sync_course("demo", FakeClient())
    answer = api_client.post("/api/ecoreps/seite/demo/browser", headers=AUTH)
    assert answer.status_code == 409 and "Zielordner" in answer.json()["detail"]


def test_course_rename_keeps_ecoreps():
    import features

    store.set_course_folder("demo", "FIMA")
    features.course_renamed("FIMA", "Finanzmathematik")
    assert store.course_folders() == {"demo": "Finanzmathematik"}


# --- Anmeldung -----------------------------------------------------------------------------------------


class FakePage:
    """Seite im Anmeldefenster: meldet nach jedem Warten den nächsten Nutzer; None schließt das Fenster."""

    def __init__(self, users, failures=0):
        self.users, self.failures, self.clicks, self.gotos, self.closed = list(users), failures, 0, 0, False

    def on(self, _event, handler):
        self.handler = handler

    def goto(self, _url, **_options):
        self.gotos += 1
        if self.gotos <= self.failures:
            raise RuntimeError("Page.goto: Timeout 30000ms exceeded.")

    def is_closed(self):
        return self.closed

    def wait_for_timeout(self, _ms):
        user = self.users.pop(0) if self.users else ""
        if user is None:
            self.closed = True
            raise RuntimeError("Target closed")
        if user:
            self.handler(SimpleNamespace(url="https://app.ecoreps.de/v2/profile/me", json=lambda: {"user_id": user}))

    def evaluate(self, script):
        assert script == fetch.CLICK_LOGIN
        self.clicks += 1
        return True


def test_login_goes_to_login_page_once_and_remembers():
    page, texts = FakePage(["anonymous-1", "", "", "abcdef123"]), []
    assert fetch._wait_for_login(page, "demo", 10, texts.append) == "abcdef…"
    assert page.clicks == 1 and store.logged_in() is True
    assert "anmelden" in texts[-1]


def test_login_with_valid_session_needs_no_click():
    page = FakePage(["abcdef123"])
    fetch._wait_for_login(page, "demo", 10, lambda text: None)
    assert page.clicks == 0


def test_login_retries_slow_page_then_gives_up():
    page = FakePage(["abcdef123"], failures=1)
    assert fetch._wait_for_login(page, "demo", 10, lambda text: None) and page.gotos == 2
    with pytest.raises(fetch.EcorepsError, match="antwortet nicht"):
        fetch._wait_for_login(FakePage([], failures=2), "demo", 10, lambda text: None)


def test_login_window_closed():
    with pytest.raises(fetch.EcorepsError, match="Fenster geschlossen"):
        fetch._wait_for_login(FakePage(["anonymous-1", None]), "demo", 10, lambda text: None)
    assert store.logged_in() is None


def test_browser_starts_with_sandbox():
    calls = []
    chromium = SimpleNamespace(launch_persistent_context=lambda _profile, **options: calls.append(options))
    for headless in (True, False):
        fetch._launch(SimpleNamespace(chromium=chromium), headless=headless)
    assert [c["chromium_sandbox"] for c in calls] == [True, True]


def test_busy_profile_is_explained():
    def launch(_profile, **_options):
        raise RuntimeError("Failed to create a ProcessSingleton for your profile directory")

    with pytest.raises(fetch.EcorepsError, match="noch ein ecoreps-Fenster"):
        fetch._launch(SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=launch)), headless=False)


def test_second_click_shows_open_login_window(api_client, platform_calls, monkeypatch):
    import app

    monkeypatch.setattr(app, "DEMO", False)
    waiting, done = threading.Event(), threading.Event()

    def login(_slug, progress):
        waiting.set()
        done.wait(10)
        return "abc"

    monkeypatch.setattr(fetch, "login", login)
    click = {"headers": AUTH, "json": {"kurs": "fima"}}
    assert api_client.post("/api/ecoreps/anmelden", **click).json() == {"gestartet": True}
    assert waiting.wait(10)
    assert api_client.post("/api/ecoreps/anmelden", **click).json() == {"ok": True, "fenster": True}
    assert platform_calls[-1] == ("show_browser", str(fetch.profile_dir()))
    done.set()
    jobs._thread.join(10)


def test_job_sync_all_runs_courses_in_order(monkeypatch):
    store.set_course_folder("demo", "FIMA")
    store.set_course_folder("kaputt", "Analysis")
    store.set_course_folder("zweit", "VWL")
    seen = []

    class Context:
        def __init__(self, slug):
            self.slug = slug

        def __enter__(self):
            seen.append(self.slug)
            if self.slug == "kaputt":
                raise RuntimeError("Netz weg")
            return FakeClient()

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(fetch, "Client", Context)
    done = []
    assert jobs.start_sync_all(on_done=lambda: done.append(1))
    _wait_for_job()
    result = jobs.status()["aufgabe"]["ergebnis"]
    assert seen == ["demo", "kaputt", "zweit"]  # Fehler eines Kurses hält die übrigen nicht auf
    assert result["kurse"] == 2 and len(result["neu"]) == 4 and done == [1]
    assert result["fehler"] == ["kaputt: Netz weg"]
    assert jobs.status()["aufgabe"]["fortschritt"]["kurse"] == 3


def test_job_sync_all_stops_on_expired_login(monkeypatch):
    store.set_course_folder("demo", "FIMA")
    store.set_course_folder("zweit", "VWL")
    seen = []

    class Expired:
        def __init__(self, slug):
            seen.append(slug)

        def __enter__(self):
            raise fetch.LoginRequired()

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(fetch, "Client", Expired)
    assert jobs.start_sync_all()
    _wait_for_job()
    assert seen == ["demo"] and jobs.status()["aufgabe"]["anmelden"] is True


def test_job_sync_all_needs_courses():
    assert jobs.start_sync_all() is False


def test_api_ecoreps_sync_all(api_client):
    assert api_client.post("/api/ecoreps/abgleich/alle").status_code == 403
    # Demo-Modus (Tests): kein Abruf
    assert api_client.post("/api/ecoreps/abgleich/alle", headers=AUTH).status_code == 400


PROFILE_COURSES = [
    {"_id": "1", "url_slug": "fima", "title": "FIMA", "active": True, "isPurchased": True},
    {"_id": "2", "url_slug": "grundlagen-der-vwl", "title": "Grundlagen der VWL", "active": True, "isPurchased": False},
    {"_id": "3", "url_slug": "angebot", "title": "Nur Angebot", "active": False, "isPurchased": False},
    {"_id": "4", "url_slug": "../x", "title": "Kaputt", "active": True},
    {"_id": "5", "url_slug": "analysis", "title": "Analysis", "active": True, "isPurchased": True},
]


def test_parse_my_courses_keeps_account_courses_only():
    assert fetch.parse_my_courses(PROFILE_COURSES) == [
        {"slug": "analysis", "titel": "Analysis", "offen": True},
        {"slug": "fima", "titel": "FIMA", "offen": True},
        {"slug": "grundlagen-der-vwl", "titel": "Grundlagen der VWL", "offen": False},
    ]
    assert fetch.parse_my_courses({"fehler": 1}) == []


def _fake_account_client(monkeypatch, seen):
    class Context:
        def __init__(self, slug):
            seen.append(slug)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def my_courses(self):
            return fetch.parse_my_courses(PROFILE_COURSES)

    monkeypatch.setattr(fetch, "Client", Context)


def test_job_course_list_shows_unassigned_courses(monkeypatch):
    seen = []
    _fake_account_client(monkeypatch, seen)
    assert jobs.start_course_list()
    _wait_for_job()
    assert seen == [fetch.ENTRY_SLUG]  # noch kein Kurs eingetragen: bekannter Einstieg
    assert jobs.status()["aufgabe"]["ergebnis"] == {"kurse": 3}

    store.set_course_folder("fima", "FIMA")
    status = jobs.status()
    assert [c["slug"] for c in status["verfuegbar"]] == ["analysis", "grundlagen-der-vwl"]
    assert status["kursliste_zeit"]


def test_job_login_without_course_reads_course_list(monkeypatch):
    seen, logins = [], []
    _fake_account_client(monkeypatch, seen)
    monkeypatch.setattr(fetch, "login", lambda slug, progress: logins.append(slug) or "abc123…")
    assert jobs.start_login()
    _wait_for_job()
    assert logins == [fetch.ENTRY_SLUG] and jobs.status()["aufgabe"]["ergebnis"] == {"nutzer": "abc123…"}
    assert len(jobs.status()["verfuegbar"]) == 3


def test_job_login_survives_failing_course_list(monkeypatch):
    class Broken:
        def __init__(self, slug):
            pass

        def __enter__(self):
            raise fetch.EcorepsError("ecoreps antwortet mit HTTP 500")

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(fetch, "Client", Broken)
    monkeypatch.setattr(fetch, "login", lambda slug, progress: "abc123…")
    store.set_course_folder("demo", "FIMA")
    assert jobs.start_login()
    _wait_for_job()
    assert jobs.status()["aufgabe"]["fehler"] is None and jobs.status()["verfuegbar"] == []


def test_api_ecoreps_course_list(api_client):
    assert api_client.post("/api/ecoreps/kursliste").status_code == 403
    assert api_client.post("/api/ecoreps/kursliste", headers=AUTH).status_code == 400  # Demo-Modus
    assert api_client.post("/api/ecoreps/anmelden", headers=AUTH, json={}).status_code == 400  # Demo-Modus


class LockedClient(FakeClient):
    """Kapitel in locked antworten mit HTTP 403 (bei ecoreps gesperrt)."""

    def __init__(self, locked, **kwargs):
        super().__init__(**kwargs)
        self.locked = set(locked)

    def chapter(self, chapter_id):
        if chapter_id in self.locked:
            raise fetch.Forbidden()
        return super().chapter(chapter_id)


def test_sync_skips_locked_chapter():
    store.set_course_folder("demo", "FIMA")
    result = pipeline.sync_course("demo", LockedClient({"c2"}))
    assert len(result["neu"]) == 1 and len(result["fehler"]) == 1 and "HTTP 403" in result["fehler"][0]


def test_sync_many_locked_chapters_means_course_expired(monkeypatch):
    store.set_course_folder("demo", "FIMA")
    monkeypatch.setattr(pipeline, "MAX_FORBIDDEN_IN_ROW", 2)
    with pytest.raises(fetch.CourseLocked) as error:
        pipeline.sync_course("demo", LockedClient({"c11", "c111", "c2"}))
    assert "reaktivieren" in str(error.value) and not isinstance(error.value, fetch.LoginRequired)


def test_sync_all_continues_after_expired_course(monkeypatch):
    store.set_course_folder("abgelaufen", "VWL")
    store.set_course_folder("demo", "FIMA")
    store.set_logged_in(True)
    seen = []

    class Context:
        def __init__(self, slug):
            self.slug = slug

        def __enter__(self):
            seen.append(self.slug)
            if self.slug == "abgelaufen":
                raise fetch.CourseLocked("Zugang zum Kurs bei ecoreps abgelaufen")
            return FakeClient()

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(fetch, "Client", Context)
    assert jobs.start_sync_all()
    _wait_for_job()
    result = jobs.status()["aufgabe"]["ergebnis"]
    assert seen == ["abgelaufen", "demo"] and result["kurse"] == 1
    assert "abgelaufen" in result["fehler"][0] and store.logged_in() is True


class _Response:
    def __init__(self, status, headers=None):
        self.status, self.headers, self.ok = status, headers or {}, 200 <= status < 300


def _client_with(monkeypatch, statuses):
    monkeypatch.setattr(fetch, "PAUSE", 0)
    waits, clock = [], [0.0]
    monkeypatch.setattr(fetch.time, "time", lambda: clock[0])
    monkeypatch.setattr(fetch.time, "sleep", lambda s: (waits.append(s), clock.__setitem__(0, clock[0] + s)))
    answers = iter(statuses)

    class Request:
        def get(self, url, headers, timeout):
            return next(answers)

    class Context:
        request = Request()

    client = fetch.Client("demo")
    client._context = Context()
    return client, waits


def test_get_retries_on_429(monkeypatch):
    client, waits = _client_with(monkeypatch, [_Response(429, {"retry-after": "7"}), _Response(429), _Response(200)])
    assert client._get("https://app.ecoreps.de/v2/x").status == 200
    assert sum(waits) == 7 + fetch.RETRY_WAIT[1]  # in 5-s-Schritten, damit „Anhalten“ greift
    assert client._pause == min(4 * fetch.PAUSE, fetch.MAX_PAUSE)  # nach zwei 429 dauerhaft langsamer


def test_get_maps_401_and_403(monkeypatch):
    client, _ = _client_with(monkeypatch, [_Response(401), _Response(403)])
    with pytest.raises(fetch.LoginRequired):
        client._get("https://app.ecoreps.de/v2/x")
    with pytest.raises(fetch.Forbidden):
        client._get("https://app.ecoreps.de/v2/x")


def test_video_format_limits_height():
    assert videos.video_format("540").startswith("bv*[height=540]+ba/bv*[height<=720]+ba/")
    assert videos.video_format("beste") == videos.video_format("quatsch") == "bv*+ba/b"
    assert store.load_settings()["videoqualitaet"] == "540"


def test_api_video_quality(api_client):
    answer = api_client.patch("/api/ecoreps/einstellungen", headers=AUTH, json={"videoqualitaet": "360"})
    assert answer.json()["videoqualitaet"] == "360"
    wrong = api_client.patch("/api/ecoreps/einstellungen", headers=AUTH, json={"videoqualitaet": "4k"})
    assert wrong.status_code == 422


def test_get_pauses_on_lasting_block_and_continues(monkeypatch):
    client, waits = _client_with(monkeypatch, [_Response(429)] * (1 + len(fetch.RETRY_WAIT)) + [_Response(200)])
    clock = [0.0]
    monkeypatch.setattr(fetch.time, "time", lambda: clock[0])
    monkeypatch.setattr(fetch.time, "sleep", lambda s: (waits.append(s), clock.__setitem__(0, clock[0] + s)))
    notes = []
    client.notice = notes.append
    assert client._get("https://app.ecoreps.de/v2/x").status == 200
    assert notes and "Pause bis" in notes[0]
    assert sum(waits) >= fetch.COOLDOWN


def test_get_gives_up_after_cooldowns(monkeypatch):
    monkeypatch.setattr(fetch, "MAX_COOLDOWNS", 1)
    monkeypatch.setattr(fetch, "COOLDOWN", 10)
    client, _ = _client_with(monkeypatch, [_Response(429)] * 50)
    clock = [0.0]
    monkeypatch.setattr(fetch.time, "time", lambda: clock[0])
    monkeypatch.setattr(fetch.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    with pytest.raises(fetch.RateLimited):
        client._get("https://app.ecoreps.de/v2/x")


def test_get_cooldown_ends_on_stop(monkeypatch):
    client, waits = _client_with(monkeypatch, [_Response(429)] * 50)
    client.stop = lambda: sum(waits) > sum(fetch.RETRY_WAIT)  # erst in der langen Pause anhalten
    with pytest.raises(fetch.RateLimited):
        client._get("https://app.ecoreps.de/v2/x")


def test_get_retries_once_after_network_error(monkeypatch):
    client, waits = _client_with(monkeypatch, [_Response(200)])
    calls = []
    real = client._context.request.get

    def flaky(url, headers, timeout):
        calls.append(url)
        if len(calls) == 1:
            raise RuntimeError("read ETIMEDOUT")
        return real(url, headers, timeout)

    client._context.request.get = flaky
    assert client._get("https://app.ecoreps.de/v2/x").status == 200
    assert fetch.NETWORK_RETRY_WAIT in waits


def test_sync_all_stops_on_lasting_block(monkeypatch):
    store.set_course_folder("demo", "FIMA")
    store.set_course_folder("zweit", "VWL")
    seen = []

    class Blocked:
        def __init__(self, slug):
            seen.append(slug)

        def __enter__(self):
            raise fetch.RateLimited()

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(fetch, "Client", Blocked)
    assert jobs.start_sync_all()
    _wait_for_job()
    assert seen == ["demo"] and "HTTP 429" in jobs.status()["aufgabe"]["fehler"]


def test_stop_ends_short_429_wait(monkeypatch):
    client, waits = _client_with(monkeypatch, [_Response(429)] * 5)
    client.stop = lambda: sum(waits) >= 10
    with pytest.raises(fetch.EcorepsError, match="angehalten"):
        client._get("https://app.ecoreps.de/v2/x")
    assert sum(waits) < fetch.RETRY_WAIT[0]


def test_401_refreshes_token_once(monkeypatch):
    client, _ = _client_with(monkeypatch, [_Response(401), _Response(200)])
    client._headers = {"Authorization": "Bearer alt"}
    monkeypatch.setattr(client, "_read_token", lambda: "neu")
    assert client._get("https://app.ecoreps.de/v2/x").status == 200
    assert client._headers == {"Authorization": "Bearer neu"}


def test_401_without_new_token_needs_login(monkeypatch):
    client, _ = _client_with(monkeypatch, [_Response(401)])
    client._headers = {"Authorization": "Bearer alt"}
    monkeypatch.setattr(client, "_read_token", lambda: "alt")
    with pytest.raises(fetch.LoginRequired):
        client._get("https://app.ecoreps.de/v2/x")


def test_pdf_only_leaves_settings_and_skips_media(monkeypatch):
    store.set_course_folder("demo", "FIMA")
    store.save_settings({"videos": True, "abschrift": True})
    before = store.load_settings()
    monkeypatch.setattr(pipeline, "_chapter_videos", lambda *args: pytest.fail("Videodownload"))
    result = pipeline.sync_course("demo", FakeClient(), pdf_only=True,
                                  transcriber=lambda *args: pytest.fail("Abschrift"))
    assert result["neu"] and not result["fehler"]
    assert store.load_settings() == before
