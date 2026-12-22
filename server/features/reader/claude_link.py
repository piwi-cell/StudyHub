"""Link „Mit Claude besprechen“: öffnet Claude Desktop mit neuem Chat, in dem Kurs, Dokument und Seite schon stehen.

Offizieller Link (Claude-Hilfe „Open Claude Desktop with a link“): `claude://claude.ai/new?q=<Text>` füllt das
Eingabefeld vor, gesendet wird erst nach Bestätigung; der Text wird bei etwa 14 000 Zeichen gekürzt. Der Auftrag bleibt
kurz: Material und Fehlerliste liest Claude selbst über den MCP-Server „studyhub“ und meldet Geübtes mit
`save_study_result` zurück.
"""

from urllib.parse import quote

MCP_NAME = "studyhub"
MAX_PROMPT = 6000  # weit unter dem Limit von Claude Desktop


def prompt(course: str, relative: str, page: int | None, mistake: dict | None = None) -> str:
    where = f"Dokument „{relative}“" + (f", Seite {page}" if page else "")
    lines = [
        "Du bist mein Lerncoach. Ich lerne gerade mit StudyHub (MCP-Server "
        f"„{MCP_NAME}“, Kurs „{course}“) und möchte mit dir an folgender Stelle weiterarbeiten:",
        f"- {where}",
    ]
    if mistake:
        lines += [f"- Dazu habe ich einen Fehler gemacht. Aufgabe: {mistake['frage']}",
                  f"- Meine letzte Antwort: {mistake.get('letzte_antwort') or '(leer)'}"]
    lines += [
        "",
        "So gehst du vor:",
        f"1. Lies die Stelle mit read_file(path=\"{relative}\"" + (f", start_page={page}" if page else "")
        + f") und meine offenen Fehler mit read_study_mistakes(course=\"{course}\").",
        "2. Beantworte meine Fragen nur aus meinen Unterlagen, mit Datei und Seite. Steht etwas nicht drin, sag das.",
        "3. Coache statt vorzutragen: kurze Beiträge, eine Frage auf einmal, erst ein Hinweis, dann die Lösung.",
        "4. Übe ich mit dir Aufgaben, speichere sie nach jeder bewerteten Antwort mit save_study_result "
        f"(Kurs, Dokument „{relative}“, Frage, meine Antwort, Urteil, Rückmeldung, Musterantwort). "
        "Dann erscheinen sie in StudyHub unter „Meine Fehler“ und im Verlauf.",
        f"5. Findest du den MCP-Server „{MCP_NAME}“ nicht, sag es mir sofort, statt zu raten.",
        "",
        "Meine Frage:",
    ]
    return "\n".join(lines)[:MAX_PROMPT]


def url(text: str) -> str:
    return "claude://claude.ai/new?q=" + quote(text, safe="")
