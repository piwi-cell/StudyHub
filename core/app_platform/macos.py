"""macOS: das bisherige Verhalten der App, unverändert hierher verschoben (open, osascript, flock, launchd)."""

import os
import re
import subprocess
import time
from pathlib import Path

from . import _launchd
from ._posix import is_locked, lock, try_lock  # noqa: F401 (Teil der Backend-Schnittstelle)
from .base import Capabilities, Job


def _osascript(lines: list[str], *argv: str, capture: bool = False) -> subprocess.CompletedProcess:
    """AppleScript ausführen; Texte gehen als Argumente mit, nie in den Quelltext des Skripts."""
    args = [part for line in lines for part in ("-e", line)]
    return subprocess.run(["osascript", *args, *argv], check=False, capture_output=capture, text=True)


def open_path(path: Path) -> None:
    subprocess.run(["open", str(path)], check=False)


def quit_program(executable: str) -> None:
    pattern = f"^{re.escape(executable)}"
    if subprocess.run(["pkill", "-f", pattern], check=False).returncode != 0:
        return  # läuft nicht
    for _ in range(20):
        if subprocess.run(["pgrep", "-f", pattern], stdout=subprocess.DEVNULL, check=False).returncode != 0:
            return
        time.sleep(0.25)


def play_video(path: Path) -> None:
    done = subprocess.run(["open", "-a", "QuickTime Player", str(path)], check=False)
    if done.returncode != 0:  # QuickTime fehlt oder startet nicht: Standard-App
        open_path(path)


def show_browser(profile: Path) -> bool:
    """Ein von Playwright gestartetes Chrome bleibt sonst hinter den anderen Fenstern (Mac-Test 19.12.2026)."""
    try:
        from AppKit import NSApplicationActivateAllWindows, NSApplicationActivateIgnoringOtherApps, NSRunningApplication
    except ImportError:
        return False
    listing = subprocess.run(["ps", "-axwwo", "pid=,command="], capture_output=True, text=True, check=False).stdout
    for line in listing.splitlines():
        if f"--user-data-dir={profile} " not in f"{line} " or "--type=" in line:  # --type: Hilfsprozesse
            continue
        app = NSRunningApplication.runningApplicationWithProcessIdentifier_(int(line.split()[0]))
        if app is not None:
            return bool(app.activateWithOptions_(
                NSApplicationActivateAllWindows | NSApplicationActivateIgnoringOtherApps))
    return False


def reveal(path: Path) -> None:
    subprocess.run(["open", "-R", str(path)], check=False)


def open_url(url: str) -> None:
    subprocess.run(["open", url], check=False)


_url_handlers: list = []  # hält das Objective-C-Objekt am Leben
_url_callbacks: list = []


def on_open_url(handler) -> None:
    """Adressen eigener Schemata (Info.plist: CFBundleURLTypes) kommen als Apple Event „GURL“ an die App."""
    try:
        import objc
        from Foundation import NSAppleEventManager, NSObject
    except ImportError:  # ohne PyObjC (Terminal-Installation): Links öffnen dann nichts
        return

    def code(text: str) -> int:
        return int.from_bytes(text.encode("ascii"), "big")

    if not _url_handlers:
        class StudyHubURLHandler(NSObject):
            @objc.typedSelector(b"v@:@@")
            def handleURL_withReply_(self, event, _reply):
                url = event.paramDescriptorForKeyword_(code("----")).stringValue()
                for callback in _url_callbacks:
                    callback(str(url))

        target = StudyHubURLHandler.alloc().init()
        _url_handlers.append(target)
        NSAppleEventManager.sharedAppleEventManager().setEventHandler_andSelector_forEventClass_andEventID_(
            target, "handleURL:withReply:", code("GURL"), code("GURL"))
    _url_callbacks.append(handler)


def notify(title: str, message: str) -> None:
    _osascript(["on run argv", "display notification (item 2 of argv) with title (item 1 of argv)", "end run"],
               title, message, capture=True)


def alert(title: str, message: str) -> None:
    _osascript(["on run argv", "display alert (item 1 of argv) message (item 2 of argv)", "end run"], title, message)


def choose_folder(prompt: str) -> Path | None:
    result = _osascript(["on run argv", "POSIX path of (choose folder with prompt (item 1 of argv))", "end run"],
                        prompt, capture=True)
    picked = result.stdout.strip()
    return Path(picked) if picked else None


def run_in_terminal(command: str) -> None:
    _osascript(["on run argv", 'tell application "Terminal" to do script (item 1 of argv)',
                'tell application "Terminal" to activate', "end run"], command)


def downloads_dir() -> Path:
    return Path.home() / "Downloads"


def cloud_dir() -> Path | None:
    folder = Path.home() / "Library/Mobile Documents/com~apple~CloudDocs"
    return folder if folder.is_dir() else None


def capabilities() -> Capabilities:
    return Capabilities(background_jobs=True, goodnotes=True, page_images=True)


# --- Hintergrund-Jobs (launchd) -----------------------------------------------

AGENTS_DIR = Path.home() / "Library/LaunchAgents"


def _domain() -> str:
    return f"gui/{os.getuid()}"


def _launchctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True, check=False)


def job_file(label: str) -> Path:
    return AGENTS_DIR / f"{label}.plist"


def job_definition(label: str) -> dict | None:
    return _launchd.read(job_file(label))


def write_job(job: Job) -> None:
    _launchd.write(job_file(job.label), job)


def job_active(label: str) -> bool:
    return _launchctl("print", f"{_domain()}/{label}").returncode == 0


def install_job(job: Job) -> None:
    write_job(job)
    _launchctl("enable", f"{_domain()}/{job.label}")  # ein früheres pause_job vergessen
    reload_job(job.label)


def reload_job(label: str) -> None:
    _launchctl("bootout", f"{_domain()}/{label}")
    _launchctl("bootstrap", _domain(), str(job_file(label)))


def pause_job(label: str) -> None:
    _launchctl("bootout", f"{_domain()}/{label}")
    _launchctl("disable", f"{_domain()}/{label}")


def remove_job(label: str) -> None:
    _launchctl("bootout", f"{_domain()}/{label}")
    _launchctl("enable", f"{_domain()}/{label}")
    job_file(label).unlink(missing_ok=True)


def prepare_update(path, data, fields):
    """Erst nach Prüfung von Signatur und Prüfsumme einhängen."""
    import io
    import shutil
    import zipfile

    dmg=path/"update.dmg"
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        item=archive.getinfo("Startguide/StudyHub-Installer.dmg")
        if item.file_size>256*1024*1024:
            raise ValueError("Größe")
        dmg.write_bytes(archive.read(item))
    mount=path/"image"
    mount.mkdir()
    subprocess.run(["/usr/bin/hdiutil","attach","-readonly","-nobrowse","-mountpoint",mount,dmg],
                   check=True,timeout=60,stdout=subprocess.DEVNULL)
    try:
        bundle=mount/"StudyHub installieren.app/Contents/Resources/StudyHub"
        if ((bundle/"BUILD.txt").read_text().strip()!=fields["build"] or
            (bundle/"SEQUENCE.txt").read_text().strip()!=fields["sequence"]
            or not (bundle/"main.py").is_file() or any(p.is_symlink() for p in bundle.rglob("*"))):
            raise ValueError("Paket")
        stage=path/"next"
        shutil.copytree(bundle,stage)
        (stage/".ilias-lerner-install").touch()
    finally:
        subprocess.run(["/usr/bin/hdiutil","detach",mount],check=True,timeout=30,stdout=subprocess.DEVNULL)


def launch_update(path,build):
    import sys
    import tempfile

    root=path.parent
    work=Path(tempfile.mkdtemp(prefix="Update-",dir=root))
    (path/"next").rename(work/"next")
    helper=Path(__file__).with_name("update_helper.py")
    with (work/"install.log").open("wb") as out:
        subprocess.Popen([sys.executable,"-I",helper,work,build,str(os.getpid())],cwd=work,
            stdin=subprocess.DEVNULL,stderr=out,stdout=out,start_new_session=True)
