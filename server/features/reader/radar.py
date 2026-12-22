"""Klausurhäufigkeit und lokale Fundstellen aus bestehenden Textfassungen."""

import re
import unicodedata
from pathlib import Path

import core
import deps
import markdown_docs
from features.reader import learning, logic, past_exams

LABELS = ("Definitheit|Konvexität|Mengen|Grenzwerte|Partielle Ableitungen|Extrema|Linearisierung|"
          "Differenzierbarkeit|Randpunkte|Logik|Lagrange-Methode|Tangentialebene|Differential|Stetigkeit|"
          "Determinanten|Höhenlinien|Ableitungen|Homogenität|Implizites Ableiten|Bijektivität|Matrizen|"
          "Kettenregel|Kettenregel und partielle Ableitungen|Gradient|Vektoren|Definitionsbereich|Umkehrfunktion")


def norm(text):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", text.casefold()))


NAMES = {norm(label): label for label in LABELS.split("|")}
TERMS = {"definitheit": ["definitheit", "positivdefinit", "negativdefinit"],
         "lagrangemethode": ["lagrange"], "grenzwerte": ["grenzwert"], "extrema": ["extremum", "extrema"],
         "bijektivitat": ["bijektiv"], "konvexitat": ["konvex"], "partielleableitungen": ["partielleableitung"],
         "linearisierung": ["linearisierung", "lineareapproximation", "linearenapproximation"],
         "implizitesableiten": ["implizitedifferentiation", "implizitesableiten", "implizitesdifferenzieren"],
         "kettenregelundpartielleableitungen": ["kettenregel"]}


def overview(folder, course):
    # KI-Übungen aus Folien sind keine Klausuren und sagen nichts über die Häufigkeit
    exams = {k: e for k, e in core.load_json(folder / past_exams.FILE_NAME, {}).get(course, {}).items()
             if e.get("art") != "entwurf"}
    stats = learning.summary(folder, course)["themen"]
    rows = {}
    covered = 0
    for exam in exams.values():
        seen = set()
        for task in exam.get("pool", []):
            for topic in task["themen"]:
                key = topic["thema_id"]
                row = rows.setdefault(key, {"id": key, "name": NAMES.get(key, key), "quellen": [],
                                            "anzahl": 0, "vorschlaege": 0, "lernen": stats.get(key)})
                row["anzahl"] += 1
                row["vorschlaege"] += int(topic["status"] == "vorschlag")
                if key not in seen:
                    row["quellen"].append(exam["titel"])
                    seen.add(key)
        covered += bool(seen)
    return {"gesamt": len(exams), "erfasst": covered,
            "themen": sorted(rows.values(), key=lambda r: (-len(r["quellen"]), r["name"]))}


def find(course, topic):
    terms = [t for t in TERMS.get(norm(topic), [norm(topic)]) if len(t) >= 4]
    hits = []
    for path in deps.mirror_files():
        rel = path.relative_to(core.MIRROR_DIR).as_posix()
        if not rel.startswith(course + "/") or path.suffix.lower() != ".pdf":
            continue
        if not re.search("skript|vorlesung|lecture|zusammenfassung", rel, re.I) or re.search("klausur|exam", rel, re.I):
            continue
        md = markdown_docs.md_path(rel)
        if not md.is_file() or not md.resolve().is_relative_to(markdown_docs.MD_DIR.resolve()):
            continue
        if markdown_docs.status(deps.mirror_path(rel), rel) != "aktuell":
            continue
        for page, text in logic.split_pages(md.read_text(encoding="utf-8")).items():
            if "inhaltsverzeichnis" in text.casefold():
                continue
            lines = [line.strip() for line in text.splitlines()
                     if ". . ." not in line and any(t in norm(line) for t in terms)]
            if lines:
                hits.append((len(lines), rel, page, lines[0][:180]))
    return [{"pfad": p, "seite": n, "text": line, "titel": Path(p).stem}
            for _, p, n, line in sorted(hits, key=lambda x: -x[0])[:3]]
