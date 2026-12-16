"""ecoreps-Quelle: Datenmodell, Druckvorlage und Ablage, mit künstlichen Antworten (keine echten Kursdaten)."""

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
