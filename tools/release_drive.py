"""Lokaler Release-Wächter für den StudyHub-Mac. Keine Kursdaten lesen."""

import fcntl
import hashlib
import json
import re
import subprocess
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

HOME = Path.home() / "Library/Application Support/StudyHubRelease"
REPO = "piwi-cell/StudyHub"
BASE = "7fca1cfb7856cc5426aa77597624425eb0b3467d"
FILE = "1TjEcQMobUw569ZOo8GktFPp0E-rYaUpp"
FIELDS = "id,name,trashed,ownedByMe,permissions(id,type,role),sha256Checksum,version"
API = "https://www.googleapis.com/drive/v3/files/" + FILE


def run(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True, timeout=300).strip()


def github(path):
    return json.loads(run("gh", "api", f"repos/{REPO}/{path}"))


def eligible(sha, pulls, runs):
    merged = any(p["merged_at"] and p["base"]["ref"] == "main" and p["merge_commit_sha"] == sha for p in pulls)
    matching = [r for r in runs if r["head_sha"] == sha and r["event"] == "push" and r["head_branch"] == "main"]
    return bool(merged and matching and max(matching, key=lambda r: r["id"])["conclusion"] == "success")


def ready(sha):
    if github("commits/main")["sha"] != sha:
        return False
    runs = github("actions/workflows/ci.yml/runs?branch=main&event=push&head_sha=" + sha)
    return eligible(sha, github(f"commits/{sha}/pulls"), runs["workflow_runs"])


def build(repo, folder):
    guide = folder / "Startguide"
    guide.mkdir()
    dmg = guide / "StudyHub-Installer.dmg"
    run("bash", "scripts/make_dmg.sh", dmg, cwd=repo)
    run("hdiutil", "verify", dmg)
    archive = folder / "StudyHub-Startpaket.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for path in (dmg, guide / "StudyHub-Start.html"):
            if path.is_symlink() or not path.stat().st_size:
                raise ValueError("Ungültiges Startpaket")
            z.write(path, path.relative_to(folder))
    with zipfile.ZipFile(archive) as z:
        if z.testzip():
            raise ValueError("ZIP-Prüfung fehlgeschlagen")
    return archive.read_bytes()


def token():
    auth = json.loads(run("security", "find-generic-password", "-s", "StudyHubRelease", "-a", "drive", "-w"))
    data = urllib.parse.urlencode(dict(auth, grant_type="refresh_token")).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", data, timeout=30) as r:
        result = json.load(r)
    if result.get("scope", "").split() != ["https://www.googleapis.com/auth/drive.file"]:
        raise ValueError("Drive-Berechtigung prüfen")
    return result["access_token"]


def drive(access, data=None, download=False):
    url = API + ("?alt=media" if download else "?fields=" + FIELDS)
    headers = {"Authorization": "Bearer " + access}
    if data is not None:
        url = url.replace("/drive/v3/", "/upload/drive/v3/") + "&uploadType=media"
        headers["Content-Type"] = "application/zip"
    req = urllib.request.Request(url, data, headers, method="PATCH" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read() if download else json.load(r)


def permissions(meta):
    if (
        meta["id"] != FILE
        or meta["name"] != "StudyHub-Startpaket.zip"
        or meta["trashed"]
        or not meta["ownedByMe"]
        or not meta["permissions"]
        or any(p["type"] in ("anyone", "domain") for p in meta["permissions"])
    ):
        raise ValueError("Drive-Ziel oder Freigabe prüfen")
    return sorted((p["id"], p["type"], p["role"]) for p in meta["permissions"])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def publish(sha, data):
    access = token()
    meta = drive(access)
    acl = permissions(meta)
    previous = drive(access, download=True)
    if digest(previous) != meta["sha256Checksum"]:
        raise ValueError("Sicherung stimmt nicht überein")
    backup = HOME / "vorher.zip"
    tmp = HOME / "backup.tmp"
    tmp.write_bytes(previous)
    if digest(tmp.read_bytes()) != digest(previous):
        raise ValueError("Sicherung defekt")
    tmp.replace(backup)
    if not ready(sha) or drive(access)["version"] != meta["version"]:
        return
    pending = HOME / "offen"
    pending.write_text(sha)
    drive(access, data)
    after = drive(access)
    if permissions(after) != acl or after["sha256Checksum"] != digest(data):
        raise ValueError("Upload prüfen, automatische Wiederholung gesperrt")
    pending.replace(HOME / "stand")
    print("Release geprüft", sha)


def check():
    if (HOME / "offen").exists():
        raise ValueError("Letzten Upload zuerst prüfen")
    sha = github("commits/main")["sha"]
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Ungültiger Commit")
    state = HOME / "stand"
    if state.exists() and state.read_text() == sha:
        return
    if not ready(sha):
        return
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        repo = folder / "repo"
        run("gh", "repo", "clone", REPO, repo, "--", "--single-branch", "--branch", "main")
        if run("git", "rev-parse", "HEAD", cwd=repo) != sha:
            return
        for ancestor in (BASE, state.read_text() if state.exists() else BASE):
            run("git", "merge-base", "--is-ancestor", ancestor, sha, cwd=repo)
        publish(sha, build(repo, folder))


if __name__ == "__main__":
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (HOME / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check()
