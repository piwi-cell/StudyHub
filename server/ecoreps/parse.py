"""Antworten der ecoreps-Schnittstelle in das Datenmodell übersetzen.

Gelesen werden nur die Felder, die StudyHub braucht. Die Kursantwort enthält viel mehr (Preise,
Kontaktangaben, Texte für die Verkaufsseite); das bleibt unbeachtet und wird nicht gespeichert.
Felder, die fehlen, führen nicht zu Fehlern, sondern zu leeren Werten: Die Schnittstelle ist nicht
öffentlich dokumentiert und kann sich ändern.
"""

import re

from ecoreps.model import SOLUTION, TASK, TEXT, Chapter, Column, Course, Part, Video

SITE = "https://ecoreps.de/courses/course"
# AdminsOnly steht in Aufgaben-Kapiteln stets direkt vor einer ExamSolution und ist deshalb
# vermutlich die Aufgabenstellung (Annahme, an einem Aufgaben-Kapitel noch zu prüfen).
KINDS = {"Text": TEXT, "ExamSolution": SOLUTION, "AdminsOnly": TASK}
VIMEO = re.compile(r"vimeo\.com/(?:video/)?(\d{6,})")


class FormatError(Exception):
    """Die Antwort hat nicht die erwartete Form (ecoreps hat die Schnittstelle geändert)."""


def chapter_nr(order: str) -> str:
    """orderString "1,1" -> "01.01", "12" -> "12"."""
    parts = [p.strip() for p in str(order or "").split(",") if p.strip()]
    return ".".join(p.zfill(2) if p.isdigit() else p for p in parts)


def _video(entry: dict) -> Video | None:
    url = entry.get("url") or entry.get("public_id") or ""
    match = VIMEO.search(url)
    if not match:
        return None
    duration = entry.get("duration")
    return Video(vimeo_id=match.group(1), url=f"https://vimeo.com/{match.group(1)}",
                 duration=duration if isinstance(duration, int) and duration > 0 else 0,
                 title=(entry.get("description") or "").strip())


def _part(entry: dict) -> Part:
    images = [i for i in entry.get("images") or [] if isinstance(i, dict) and i.get("url")]
    videos = [v for v in (_video(e) for e in entry.get("videos") or [] if isinstance(e, dict)) if v]
    return Part(
        id=str(entry.get("_id") or entry.get("id") or ""),
        kind=KINDS.get(entry.get("type"), TEXT),
        title=(entry.get("title") or "").strip() if entry.get("hasTitle", True) else "",
        image_url=images[0]["url"] if images else "",
        videos=videos,
        updated_at=entry.get("updatedAt") or "",
        reference=str(entry.get("referencesSectionId") or ""),
    )


def _chapter(entry: dict, course_slug: str, column_slug: str, level: int) -> Chapter:
    if not isinstance(entry, dict) or not entry.get("_id"):
        raise FormatError("Kapitel ohne _id")
    stats = entry.get("stats") if isinstance(entry.get("stats"), dict) else {}
    chapter_id = str(entry["_id"])
    return Chapter(
        id=chapter_id,
        nr=chapter_nr(entry.get("orderString", "")),
        title=(entry.get("title") or "").strip(),
        level=level,
        has_content=bool(entry.get("hasSections", True)),
        url=f"{SITE}/{course_slug}/{column_slug}/{chapter_id}",
        changed_at=entry.get("contentChangedAt") or entry.get("updatedAt") or "",
        videos_duration=stats.get("videosDuration") or 0,
        children=[_chapter(c, course_slug, column_slug, level + 1) for c in entry.get("subchapters") or []],
    )


def parse_course(data: dict) -> Course:
    """Kursantwort (/v2/content/courses/<slug>) -> Kurs mit Bereichen und Kapitelbaum, ohne Abschnitte."""
    if not isinstance(data, dict) or not isinstance(data.get("columns"), list):
        raise FormatError("Kursantwort ohne columns")
    slug = str(data.get("url_slug") or "")
    course = Course(slug=slug, title=(data.get("title") or slug).strip())
    for position, entry in enumerate(data["columns"], 1):
        column_slug = str(entry.get("url_slug") or entry.get("id") or position)
        column = Column(slug=column_slug, title=(entry.get("title") or "").strip(), position=position)
        column.chapters = [_chapter(c, slug, column_slug, 0) for c in entry.get("chapters") or []]
        course.columns.append(column)
    return course


def parse_chapter(data: dict, chapter: Chapter) -> Chapter:
    """Kapitelantwort (/v2/content/chapters/<id>) -> Abschnitte und Änderungsstand in chapter eintragen."""
    if not isinstance(data, dict) or not isinstance(data.get("sections"), list):
        raise FormatError("Kapitelantwort ohne sections")
    if str(data.get("_id", chapter.id)) != chapter.id:
        raise FormatError("Kapitelantwort gehört zu einem anderen Kapitel")
    chapter.parts = [_part(s) for s in data["sections"] if isinstance(s, dict)]
    chapter.changed_at = data.get("contentChangedAt") or chapter.changed_at
    stats = data.get("stats") if isinstance(data.get("stats"), dict) else {}
    chapter.videos_duration = stats.get("videosDuration") or sum(v.duration for p in chapter.parts for v in p.videos)
    return chapter


CHAPTER_KEYS = ("_id", "title", "orderString", "hasSections", "updatedAt", "contentChangedAt")


def _chapter_skeleton(entry: dict) -> dict:
    out = {k: entry[k] for k in CHAPTER_KEYS if k in entry}
    if isinstance(entry.get("stats"), dict) and "videosDuration" in entry["stats"]:
        out["stats"] = {"videosDuration": entry["stats"]["videosDuration"]}
    out["subchapters"] = [_chapter_skeleton(c) for c in entry.get("subchapters") or [] if isinstance(c, dict)]
    return out


def course_skeleton(data: dict) -> dict:
    """Nur die Felder der Kursantwort, die parse_course liest; so wird sie gespeichert."""
    if not isinstance(data, dict) or not isinstance(data.get("columns"), list):
        raise FormatError("Kursantwort ohne columns")
    return {
        "url_slug": data.get("url_slug"),
        "title": data.get("title"),
        "columns": [
            {"url_slug": c.get("url_slug"), "id": c.get("id"), "title": c.get("title"),
             "chapters": [_chapter_skeleton(ch) for ch in c.get("chapters") or [] if isinstance(ch, dict)]}
            for c in data["columns"] if isinstance(c, dict)
        ],
    }
