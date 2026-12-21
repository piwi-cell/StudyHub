"""Einmalige Dateiauswahl im Systembrowser. Nur der Refresh-Token bleibt im Schlüsselbund."""

import base64
import hashlib
import json
import secrets
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

import keyring

CLIENT = "616770753889-kidpk4fb5t3p5e85coobsf4cri6q2lmg.apps.googleusercontent.com"
SERVICE = "StudyHubUpdates"
ENDPOINT = "https://studyhub-mannheim.pages.dev/updates/token"


def exchange(**params):
    req = urllib.request.Request(
        ENDPOINT, json.dumps(params).encode(), {"Content-Type": "application/json", "User-Agent": "StudyHub-Mac/1.2"}
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.load(res)


def picker(result, nonce):
    config = json.dumps([result["access"], result["picker"], nonce]).replace("<", "\\u003c")
    return (
        """<meta charset=utf-8><title>StudyHub</title>Bitte StudyHub-Startpaket.zip auswählen.
    <script src="https://apis.google.com/js/api.js"></script><script>
    const [access,key,nonce]="""
        + config
        + """;
    gapi.load("picker",()=>new google.picker.PickerBuilder()
      .setAppId("616770753889").setOAuthToken(access).setDeveloperKey(key)
      .addView(new google.picker.DocsView().setOwnedByMe(false).setQuery("StudyHub-Startpaket.zip"))
      .addView(new google.picker.DocsView().setQuery("StudyHub-Startpaket.zip"))
      .setCallback(d=>{
        if(["picked","cancel"].includes(d.action))
          location.replace("/done?state="+nonce+"&id="+encodeURIComponent(d.docs?.[0]?.id||""))
      }).build().setVisible(true))</script>"""
    )


def connect(file_id, allowed, opener=webbrowser.open):
    verifier = secrets.token_urlsafe(48)
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    result = {}
    finished = False
    saved = False

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            nonlocal finished, saved
            if self.headers.get("Host") != host:
                return self.send_error(400)
            url = urllib.parse.urlsplit(self.path)
            query = dict(urllib.parse.parse_qsl(url.query))
            try:
                if url.path == "/" and not result and query.get("state") == state:
                    result.update(exchange(code=query["code"], port=server.server_port, verifier=verifier))
                    if not allowed(result["access"]):
                        return self.page(picker(result, nonce))
                elif url.path == "/done" and result and query.get("state") == nonce:
                    if query.get("id") != file_id or not allowed(result["access"]):
                        raise ValueError("Freigabe")
                else:
                    return self.send_error(404)
                keyring.set_password(SERVICE, "drive", result["refresh"])
                saved = True
            except Exception:
                pass
            finished = True
            self.page(
                "<meta charset=utf-8>"
                + (
                    "Verbunden. Zurück zu StudyHub."
                    if saved
                    else "Keine Verbindung. Bitte die Einladung und das Google-Konto prüfen."
                )
            )

        def page(self, body):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body.encode())

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.timeout = 1
        server.handle_error = lambda *args: None
        host = f"127.0.0.1:{server.server_port}"
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        params = dict(
            client_id=CLIENT,
            redirect_uri=f"http://{host}/",
            access_type="offline",
            prompt="consent",
            response_type="code",
            scope="https://www.googleapis.com/auth/drive.file",
            state=state,
            code_challenge_method="S256",
            code_challenge=challenge,
        )
        opener("https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params))
        end = time.monotonic() + 300
        while not finished and time.monotonic() < end:
            server.handle_request()
    return saved
