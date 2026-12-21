"""Installiert den lokalen Agenten erst nach erfolgreichem Drive-Lesetest."""

import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import release_drive as release


def install():
    home = release.HOME
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    release.permissions(release.drive(release.token()))
    gh = shutil.which("gh")
    if not gh:
        raise RuntimeError("GitHub CLI fehlt")
    release.github("commits/main")
    name = "de.studyhub.release"
    path = Path.home() / "Library/LaunchAgents" / (name + ".plist")
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(exist_ok=True)
    script = home / "release_drive.py"
    shutil.copyfile(release.__file__, script)
    config = dict(
        Label=name,
        ProgramArguments=[sys.executable, "-I", "-u", str(script)],
        EnvironmentVariables=dict(
            PATH=str(Path(gh).parent) + ":/usr/bin:/bin:/usr/sbin:/sbin", GH_PROMPT_DISABLED="1", LANG="en_US.UTF-8"
        ),
        RunAtLoad=True,
        StartInterval=600,
        StandardOutPath=str(home / "release.log"),
        StandardErrorPath=str(home / "error.log"),
    )
    path.write_bytes(plistlib.dumps(config))
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", path], check=True)


if __name__ == "__main__":
    install()
