"""Einmalige lokale Anmeldung mit Desktop-OAuth und Google Picker."""

import json
import secrets
import sys
import urllib.parse
import urllib.request
import webbrowser
from getpass import getpass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import keyring
import release_drive as release

PAGE = """<!doctype html><meta charset=utf-8><title>StudyHub</title>
<p>Bitte StudyHub-Startpaket.zip auswählen. Danach dieses Fenster schließen.</p>
<script src="https://apis.google.com/js/api.js"></script>
<script>
gapi.load('picker', () => new google.picker.PickerBuilder()
.setAppId(PROJECT).setDeveloperKey(KEYVALUE).setOAuthToken(ACCESS)
.addView(new google.picker.DocsView().setQuery('StudyHub-Startpaket.zip'))
.setCallback(d => {
 if (d.action === 'picked') {
 document.body.textContent = d.docs[0].id === TARGET ?
 'Auswahl erfolgt. Zurück zum Terminal.' : 'Falsche Datei. Einrichtung abbrechen.';
 }
}).build().setVisible(true));
</script>"""


def connect(path):
    client = json.loads(path.read_text())["installed"]
    key = getpass("Auf Picker API beschränkter API-Key: ")
    state = secrets.token_urlsafe()
    auth = dict(client_id=client["client_id"], client_secret=client["client_secret"])
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            if q.get("state") != [state] or "code" not in q or result:
                self.send_error(400)
                return
            data = urllib.parse.urlencode(
                dict(auth, redirect_uri=redirect, code=q["code"][0], grant_type="authorization_code")
            ).encode()
            with urllib.request.urlopen("https://oauth2.googleapis.com/token", data, timeout=30) as r:
                result.update(json.load(r))
            page = PAGE
            for tag, value in dict(
                PROJECT=client["client_id"].split("-")[0],
                KEYVALUE=key,
                ACCESS=result["access_token"],
                TARGET=release.FILE,
            ).items():
                page = page.replace(tag, json.dumps(value).replace("<", r"\u003c"))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(page.encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        redirect = f"http://127.0.0.1:{server.server_port}/"
        query = dict(
            client_id=auth["client_id"],
            redirect_uri=redirect,
            response_type="code",
            state=state,
            scope="https://www.googleapis.com/auth/drive.file",
            access_type="offline",
            prompt="consent",
        )
        webbrowser.open("https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(query))
        server.timeout = 180
        server.handle_request()
    if not result.get("refresh_token"):
        raise RuntimeError("Anmeldung unvollständig")
    input("Nach Auswahl der bisherigen ZIP im Google Picker Enter drücken.")
    release.permissions(release.drive(result["access_token"]))
    keyring.set_password("StudyHubRelease", "drive", json.dumps(dict(auth, refresh_token=result["refresh_token"])))
    print("Zieldatei geprüft. Noch kein Upload.")


if __name__ == "__main__":
    connect(Path(sys.argv[1]))
