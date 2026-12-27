"""Ergebnis einer Probeklausur: Werte zum Auspacken, Platz unter den eigenen Klausuren und die korrigierte Klausur."""

from html import escape
from pathlib import Path

import ai
import html_pdf
from features.reader import mock_exam, paper, profiles

TEMPLATE = Path(__file__).parent / "korrektur.html"
VERDICTS = {"richtig": "✓", "teilweise": "½", "falsch": "✗", "offen": "–"}


def _place(rows: list[dict], own: dict, key: str) -> int:
    """Gleiche Ergebnisse teilen sich den besseren Platz."""
    return 1 + sum(row[key] > own[key] for row in rows)


def summary(data_dir: Path, course: str, attempt: dict | None) -> dict | None:
    """Alles für die Ergebniskarte. Solange das Ergebnis verdeckt ist, steht hier nur, dass es bereitliegt."""
    if not attempt or attempt["bewertung"] is None or attempt.get("modus") == "sofort":
        return None
    if attempt.get("verdeckt"):
        return {"verdeckt": True, "titel": attempt.get("titel")}
    rows = mock_exam.ranking(data_dir, course)
    percent, strict = mock_exam.percent(attempt), mock_exam.percent(attempt, follow_up=False)
    result = {"verdeckt": False, "titel": attempt.get("titel"), "prozent": percent, "prozent_ohne": strict,
              "folgefehler": profiles.sheet(course).folgefehler and strict != percent,
              "spruch": profiles.saying(course, percent), "rang": None}
    if attempt.get("gesamtpunkte"):
        result.update(punkte=mock_exam.points(attempt), punkte_ohne=mock_exam.points(attempt, follow_up=False),
                      max_punkte=attempt["gesamtpunkte"])
    if attempt.get("papier"):
        result.update(sekunden=round(attempt["papier"]["summe"]), minuten=attempt["papier"]["minuten"])
    own = next((row for row in rows if row["id"] == attempt["id"]), None)
    if own:
        index = rows.index(own)
        result["rang"] = {
            "platz": _place(rows, own, "prozent"), "platz_ohne": _place(rows, own, "prozent_ohne"), "von": len(rows),
            "vorher": rows[index - 1]["prozent"] if index else None,
            "klausuren": [{"titel": row.get("titel") or "Probeklausur", "zeit": row["zeit"], "prozent": row["prozent"],
                           "prozent_ohne": row["prozent_ohne"], "diese": row is own} for row in rows]}
    result["abschnitte"] = _sections(attempt)
    return result


def _sections(attempt: dict) -> list[dict]:
    """Punkte je Abschnitt des Klausurlayouts, z. B. Mikro und Makro."""
    found: dict[str, list[float]] = {}
    for task, grade in zip(attempt["aufgaben"], attempt["bewertung"], strict=True):
        if task.get("abschnitt") and "max_punkte" in grade:
            row = found.setdefault(task["abschnitt"], [0, 0])
            row[0] += grade["punkte"]
            row[1] += grade["max_punkte"]
    return [{"titel": name, "punkte": got, "max_punkte": top} for name, (got, top) in found.items()] \
        if len(found) > 1 else []


def _points(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def _note(task: dict, grade: dict, index: int) -> str:
    score = f"<b>{_points(grade['punkte'])}/{_points(grade['max_punkte'])}</b>" if "max_punkte" in grade else ""
    steps = "".join(
        f"<li class={'voll' if s['punkte'] == s['max_punkte'] else 'fehlt'}>{escape(s['schritt'])}: "
        f"{_points(s['punkte'])}/{_points(s['max_punkte'])}{' (Folgefehler)' if s['folgefehler'] else ''}</li>"
        for s in grade.get("schritte") or [])
    appeal = grade.get("einspruch")
    before = appeal["vorher"].get("punkte") if appeal else None
    same = before is not None and before == grade.get("punkte")
    change = "geprüft, es bleibt dabei" if same else "neu bewertet" + (
        "" if before is None else f", vorher {_points(before)}")
    revised = f"<p class=neu>Nach Einspruch {change}</p>" if appeal else ""
    if follow := grade.get("folgepruefung"):
        revised += (f"<p class=neu>Folgefehler neu geprüft nach Einspruch zu Aufgabe {escape(follow['aufgabe'])}, "
                    f"vorher {_points(follow['vorher']['punkte'])}</p>")
    verdict = grade["urteil"]
    # Volle Punkte über einen Folgefehler gelten als „teilweise“, auf der Klausur zählt aber die Punktzahl
    full = "max_punkte" in grade and grade["punkte"] == grade["max_punkte"]
    mark = VERDICTS["richtig" if full else verdict]
    return (f"<article class={verdict} data-aufgabe={index}><h2><i>{mark}</i> Aufgabe "
            f"{escape(str(task.get('nummer') or index + 1))} {score}</h2>"
            f"<p>{escape(grade.get('rueckmeldung') or '')}</p>"
            f"{f'<ul>{steps}</ul>' if steps else ''}{revised}"
            f"<button type=button data-einspruch={index}>Einspruch</button></article>")


def _total(course: str, attempt: dict) -> str:
    percent, strict = mock_exam.percent(attempt), mock_exam.percent(attempt, follow_up=False)
    lines = f"<p class=summe>{percent} %</p>"
    if attempt.get("gesamtpunkte"):
        lines += f"<p>{_points(mock_exam.points(attempt))} von {_points(attempt['gesamtpunkte'])} Punkten</p>"
    if strict != percent and profiles.sheet(course).folgefehler:
        lines += f"<p>Ohne Folgefehler {strict} %</p>"
    sections = "".join(f"<li>{escape(s['titel'])}: {_points(s['punkte'])}/{_points(s['max_punkte'])}</li>"
                       for s in _sections(attempt))
    return f"<div>{lines}{f'<ul>{sections}</ul>' if sections else ''}</div>"


def correction_html(data_dir: Path, course: str, attempt: dict, image_url) -> str:
    """Eigene Seiten mit Rahmen um die Antworten und Anmerkungen am Rand. `image_url(nr)` liefert die Bildadresse."""
    reading = attempt["papier"].get("lesung") or {"antworten": [], "blaetter": {}}
    fields = (paper.fields(data_dir, attempt["id"]) if attempt["papier"].get("abgabe", {}).get("pdf") else [])
    noted: set[int] = set()
    sheets = []
    total = len(paper.pages(data_dir, attempt["id"]))
    for number in range(1, total + 1):
        here = [i for i, answer in enumerate(reading["antworten"]) if number in answer["bilder"]]
        frames = "".join(
            f"<span class='rahmen {attempt['bewertung'][f['aufgabe']]['urteil']}' style='left:{f['x']:.2%};"
            f"top:{f['y']:.2%};width:{f['b']:.2%};height:{f['h']:.2%}'></span>"
            for f in fields if f["blatt"] == reading["blaetter"].get(str(number)) and f["aufgabe"] in here)
        notes = "".join(_note(attempt["aufgaben"][i], attempt["bewertung"][i], i) for i in here if i not in noted)
        if number == 1:
            notes = _total(course, attempt) + notes
        noted |= set(here)
        sheets.append(f"<section><div class=seite><img src='{escape(image_url(number))}' alt='Seite {number}'>{frames}"
                      f"</div><aside>{notes}</aside></section>")
    rest = [i for i in range(len(attempt["aufgaben"])) if i not in noted]
    if rest:
        notes = "".join(_note(attempt["aufgaben"][i], attempt["bewertung"][i], i) for i in rest)
        sheets.append(f"<section class=rest><h1>Ohne zugeordnetes Blatt</h1>{notes}</section>")
    return TEMPLATE.read_text(encoding="utf-8").replace("@@TITEL@@", escape(attempt["titel"])).replace(
        "@@SEITEN@@", "\n".join(sheets))


def require_open(attempt: dict) -> None:
    if attempt["bewertung"] is None or attempt.get("verdeckt") or not attempt.get("papier"):
        raise ai.AIError("Die korrigierte Klausur gibt es nach dem Auspacken")


def correction_pdf(data_dir: Path, course: str, attempt: dict) -> Path:
    require_open(attempt)
    target = paper.folder(data_dir, attempt["id"])
    file = target / "korrektur.pdf"
    if not file.exists():
        source = target / "korrektur.html"
        source.write_text(correction_html(data_dir, course, attempt, lambda n: f"seiten/{n:02}.jpg"), encoding="utf-8")
        try:
            html_pdf.render(source, file)
        except html_pdf.PdfError as error:
            raise ai.AIError(str(error)) from None
    return file
