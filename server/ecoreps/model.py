"""Datenmodell der ecoreps-Quelle: Kurs, Bereich (Spalte), Kapitel, Abschnitt, Video."""

from dataclasses import dataclass, field

# Art eines Abschnitts im Kapitel. Die Schnittstelle nennt sie Text, ExamSolution und AdminsOnly.
TEXT, TASK, SOLUTION = "text", "aufgabe", "loesung"


@dataclass
class Video:
    vimeo_id: str
    url: str
    duration: int = 0  # Sekunden, 0 = unbekannt
    title: str = ""


@dataclass
class Part:
    """Ein Abschnitt eines Kapitels: genau ein Bild mit dem gesetzten Inhalt, darunter seine Videos."""

    id: str
    kind: str = TEXT
    title: str = ""
    image_url: str = ""
    videos: list[Video] = field(default_factory=list)
    updated_at: str = ""
    reference: str = ""  # Abschnitt eines anderen Kapitels, auf den dieser verweist (Altklausuren nach Thema)


@dataclass
class Chapter:
    id: str
    nr: str  # "01.01" aus orderString "1,1"
    title: str
    level: int = 0
    has_content: bool = True  # False: reiner Gliederungspunkt ohne Abschnitte
    url: str = ""
    changed_at: str = ""
    videos_duration: int = 0
    parts: list[Part] = field(default_factory=list)
    children: list["Chapter"] = field(default_factory=list)


@dataclass
class Column:
    """Bereich eines Kurses, z. B. „Zusammenfassung“ oder „Altklausuren nach Termin“."""

    slug: str
    title: str
    position: int
    chapters: list[Chapter] = field(default_factory=list)

    @property
    def folder(self) -> str:
        return f"{self.position:02d} {self.title}"


@dataclass
class Course:
    slug: str
    title: str
    columns: list[Column] = field(default_factory=list)

    def walk(self):
        """(Bereich, Kapitel) für alle Kapitel in Lesereihenfolge, auch Unterkapitel."""

        def visit(column, chapters):
            for chapter in chapters:
                yield column, chapter
                yield from visit(column, chapter.children)

        for column in self.columns:
            yield from visit(column, column.chapters)

    def walk_paths(self):
        """(Bereich, Kapitel, übergeordnete Kapitel) für alle Kapitel in Lesereihenfolge."""

        def visit(column, chapters, parents):
            for chapter in chapters:
                yield column, chapter, parents
                yield from visit(column, chapter.children, (*parents, chapter))

        for column in self.columns:
            yield from visit(column, column.chapters, ())
