"""Feedback aus der App an den Entwickler (Dienst: tools/feedback, Einrichtung: docs/feedback.md).

Gesendet wird nur auf Klick und nur, was die Person im Fenster sieht: Text, freiwilliger Kontakt, App-Version.
"""

import json
import os
import urllib.error
import urllib.request

import core

URL = "https://studyhub-feedback.juliuspiwaronas.workers.dev"


class FeedbackError(Exception):
    """Meldung für die Oberfläche."""


def send(text: str, contact: str, version: str) -> None:
    url = os.environ.get("STUDYHUB_FEEDBACK_URL", URL) + "/v1/feedback"
    body = json.dumps({"text": text, "kontakt": contact, "version": version}).encode()
    request = urllib.request.Request(url, body, {"Content-Type": "application/json", "User-Agent": "StudyHub-Mac"})
    try:
        with urllib.request.urlopen(request, timeout=20):
            pass
    except urllib.error.HTTPError as error:
        core.log(f"Feedback nicht gesendet: HTTP {error.code}")
        if error.code == 429:
            raise FeedbackError("Gerade wird kein weiteres Feedback angenommen. Bitte morgen noch einmal.") from None
        raise FeedbackError("Der Feedback-Dienst antwortet gerade nicht. Bitte später noch einmal.") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
        core.log(f"Feedback nicht gesendet: {type(error).__name__}")
        raise FeedbackError("Keine Verbindung. Prüfe das Internet und versuche es noch einmal.") from None
