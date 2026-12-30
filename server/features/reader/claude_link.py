"""Link „Mit Claude besprechen“: öffnet Claude Desktop mit neuem Chat, in dem Kurs, Dokument und Seite schon stehen.

Offizieller Link (Claude-Hilfe „Open Claude Desktop with a link“): `claude://claude.ai/new?q=<Text>` füllt das
Eingabefeld vor, gesendet wird erst nach Bestätigung; der Text wird bei etwa 14 000 Zeichen gekürzt. Der Auftrag bleibt
kurz: Material und Fehlerliste liest Claude selbst über den MCP-Server „studyhub“ und meldet Geübtes mit
`save_study_result` zurück.
"""

from urllib.parse import quote

MCP_NAME = "studyhub"
MAX_TALK = 6  # so viele Fragen aus dem Tab „Fragen“ gehen höchstens mit
MAX_ANSWER = 700  # Zeichen je Antwort
MAX_PROMPT = 6000  # weit unter dem Limit von Claude Desktop


def prompt(course: str, relative: str, page: int | None, mistake: dict | None = None,
           talk: list[dict] | None = None) -> str:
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
        + f") und meine offenen Fehler mit read_study_mistakes(course=\"{course}\"). Liefert read_file dort kaum Text "
        "(gescannt, Formeln, Grafiken), sieh dir die Seite mit view_pages an.",
        "2. Beantworte meine Fragen aus meinen Unterlagen, mit Datei und Seite. Steht etwas nicht drin, sag das. "
        "Allgemeinwissen und stoffunabhängige Lerntaktiken darfst du ergänzen, getrennt und als solche gekennzeichnet.",
        "3. Coache statt vorzutragen: kurze Beiträge, eine Frage auf einmal, erst ein Hinweis, dann die Lösung.",
        "4. Übe ich mit dir Aufgaben, speichere sie nach jeder bewerteten Antwort mit save_study_result "
        f"(Kurs, Dokument „{relative}“, Frage, meine Antwort, Urteil, Rückmeldung, Musterantwort). "
        "Dann erscheinen sie in StudyHub unter „Meine Fehler“ und im Verlauf.",
        f"5. Findest du den MCP-Server „{MCP_NAME}“ nicht, sag es mir sofort, statt zu raten.",
    ]
    ending = "\n\nMeine Frage:"
    text = "\n".join(lines) + _talk(talk or [], MAX_PROMPT - len("\n".join(lines)) - len(ending))
    return text[:MAX_PROMPT - len(ending)] + ending


def _talk(talk: list[dict], room: int) -> str:
    """Bisheriges Gespräch aus StudyHub, neueste Fragen zuerst berücksichtigt, in zeitlicher Reihenfolge."""
    head = ("\n\nDas habe ich in StudyHub zu diesem Dokument schon gefragt (nur zur Einordnung; was als "
            "„im Lernstand“ markiert ist, nicht noch einmal melden):")
    room -= len(head)
    blocks = []
    for item in reversed(talk[-MAX_TALK:]):
        answer = " ".join(item["antwort"].split())
        answer = answer if len(answer) <= MAX_ANSWER else answer[:MAX_ANSWER].rstrip() + " …"
        where = f" (Seite {item['seite']})" if item.get("seite") else ""
        if item.get("eingetragen"):
            where += " [im Lernstand]"
        block = f"\n- Frage{where}: {' '.join(item['frage'].split())[:400]}\n  Antwort: {answer}"
        if len(block) > room:
            break
        blocks.append(block)
        room -= len(block)
    return head + "".join(reversed(blocks)) if blocks else ""


def url(text: str) -> str:
    return "claude://claude.ai/new?q=" + quote(text, safe="")
