"""ecoreps-Quelle: Datenmodell, Druckvorlage und Ablage, mit künstlichen Antworten (keine echten Kursdaten)."""

import json
import re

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


def test_render_qr_and_custom_link():
    html = _rendered(CHAPTER, "c11", video_link=lambda v: f"studyhub://video/{v.vimeo_id}",
                     qr=lambda url: f"<svg data-url='{url}'></svg>")
    assert 'href="studyhub://video/1006954558"' in html
    assert "<svg data-url='studyhub://video/1006954759'>" in html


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
    assert client.calls["pdf"] == 2  # neu gesetzt; das Kapitel ohne Lösungen bleibt inhaltsgleich
    assert result["neu"] == ["FIMA/ecoreps/02 Altklausuren nach Termin/01.01 Aufgabe 1.pdf"]
    assert 'class="solutions"' in client.pdf_inputs[1][0]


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
    assert store.load_settings() == {"loesungen": "inline", "abschrift": False}
    assert store.save_settings({"loesungen": "ende", "fremd": 1}) == {"loesungen": "ende", "abschrift": False}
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
    assert status["einstellungen"] == {"loesungen": "inline", "abschrift": False}

    added = api_client.post("/api/ecoreps/kurse", headers=AUTH,
                            json={"kurs": "https://ecoreps.de/courses/course/fima", "ordner": "FIMA"})
    assert added.json() == {"kurs": "fima", "ordner": "FIMA"}
    assert api_client.post("/api/ecoreps/kurse", headers=AUTH, json={"kurs": "fima"}).status_code == 400
    assert api_client.post("/api/ecoreps/kurse", headers=AUTH, json={"kurs": "../x", "ordner": "A"}).status_code == 400
    assert api_client.get("/api/ecoreps", headers=AUTH).json()["kurse"][0]["ordner"] == "FIMA"

    settings = api_client.patch("/api/ecoreps/einstellungen", headers=AUTH, json={"loesungen": "ende"})
    assert settings.json() == {"loesungen": "ende", "abschrift": False}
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
    assert answer.json() == {"loesungen": "inline", "abschrift": True}
