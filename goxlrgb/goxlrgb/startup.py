"""Starting with Windows: our service and the custom utility.

Only one utility can run at a time, so the original can't start with Windows too. It's only ever
removed from startup when the user has agreed to that.
"""
import os
import subprocess
import sys
from pathlib import Path

from . import ROOT

FOLDER = Path(os.environ.get("GOXLRGB_STARTUP")  # tests use another one
              or Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup")
OURS, UTILITY = "GoXLRGB.lnk", "GoXLR Utility.lnk"  # the utility looks for its own by this name
CUSTOM = ROOT / "custom-utility" / "goxlr-daemon.exe"


def background_python():
    return Path(sys.executable).with_name("pythonw.exe")


def make_link(link, target, arguments, folder):
    script = ("$l = (New-Object -ComObject WScript.Shell).CreateShortcut($env:L_LINK); "
              "$l.TargetPath = $env:L_TARGET; $l.Arguments = $env:L_ARGS; "
              "$l.WorkingDirectory = $env:L_DIR; $l.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW, env={
        **os.environ, "L_LINK": str(link), "L_TARGET": str(target), "L_ARGS": arguments,
        "L_DIR": str(folder)})


def originals(folder=FOLDER):
    """Startup shortcuts that open a utility other than ours."""
    script = ("$s = New-Object -ComObject WScript.Shell; "
              "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
              "Get-ChildItem -LiteralPath $env:L_DIR -Filter *.lnk | ForEach-Object { "
              "$_.FullName + '|' + $s.CreateShortcut($_.FullName).TargetPath }")
    result = subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True,
                            capture_output=True, encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW,
                            env={**os.environ, "L_DIR": str(folder)})
    found = []
    for line in result.stdout.splitlines():
        link, _, target = line.partition("|")
        target = Path(target)
        if target.name.lower() in ("goxlr-daemon.exe", "goxlr-launcher.exe") and target != CUSTOM:
            found.append(Path(link))
    return found


def turn_on(folder=FOLDER, replace=False):
    """False if the original utility is in the way, and replace doesn't allow removing it."""
    if not CUSTOM.exists():
        raise ValueError(f"The custom utility is missing: {CUSTOM}")
    in_the_way = originals(folder)
    if in_the_way and not replace:
        return False
    for link in in_the_way:
        link.unlink()
    make_link(folder / OURS, background_python(), "-m goxlrgb service", ROOT)
    make_link(folder / UTILITY, CUSTOM, "", CUSTOM.parent)
    return True


def turn_off(folder=FOLDER):
    if folder / UTILITY not in originals(folder):
        (folder / UTILITY).unlink(missing_ok=True)
    (folder / OURS).unlink(missing_ok=True)


def is_on(folder=FOLDER):
    return (folder / OURS).exists()
