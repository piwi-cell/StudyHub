"""Erkennt den Zugangshinweis der Uni ohne Cookies oder Anmeldedaten."""
import html
import re
from datetime import datetime
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
from zoneinfo import ZoneInfo

import core

MESSAGE = "ILIAS benötigt das Uni-VPN oder Campusnetz. Verbinde dich und versuche es erneut."


def holiday(now=None):
    day = (now or datetime.now(ZoneInfo("Europe/Berlin"))).date().isoformat()
    return "2026-12-23" <= day <= "2027-01-10"


def university(url):
    parts = urlsplit(url)
    return parts.scheme == "https" and (parts.hostname or "").endswith(".uni-mannheim.de")


class UniversityOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if university(newurl):
            return super().redirect_request(req, fp, code, msg, headers, newurl)
        return None


def classify(url, body):
    if not university(url):
        return "unknown"
    path = urlsplit(url).path.lower()
    text = " ".join(html.unescape(re.sub("<[^>]+>", " ", body)).lower().split())
    if "/vpn/" in path or ("vpn" in text and any(term in text for term in (
        "nur über", "nur noch", "nur mit", "nur aus", "universitätsnetz", "uni-netz",
        "campusnetz", "vpn erforderlich", "vpn benötigt", "vpn required", "only accessible",
        "only available", "only via", "only through", "on campus",
    ))):
        return "vpn"
    if urlsplit(url).hostname in ("ilias.uni-mannheim.de", "idp.uni-mannheim.de") and any(
        marker in body.lower() for marker in ("ilias.php", "login.php", "ilias-ui", "shibboleth", "j_username")
    ):
        return "open"
    return "unknown"


def probe():
    try:
        try:
            response = build_opener(UniversityOnly()).open(core.ILIAS_URL, timeout=6)
        except HTTPError as error:
            response = error
        with response:
            status = classify(response.url, response.read(196608).decode("utf-8", "replace"))
            return "unknown" if status == "open" and response.status != 200 else status
    except (OSError, HTTPException, ValueError):
        return "unknown"
