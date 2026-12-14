"""Starting when you log in: our service and the custom utility. The same idea as startup.py, for Linux.

Only one utility can run at a time, so the original can't start too. It's only ever removed from startup when the user
has agreed to that.
"""
import os
import shlex
import subprocess
import sys
import threading
from pathlib import Path

from . import INSTALLED, ROOT

FOLDER = Path(os.environ.get("GOXLRGB_STARTUP")  # tests use another one
              or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart")
OURS, UTILITY = "goxlrgb.desktop", "goxlr-daemon.desktop"  # every utility uses this name for its own
CUSTOM = ROOT / "custom-utility" / "goxlr-daemon"


def background_python():
    return Path(sys.executable)


def service_command():
    return ["/usr/bin/goxlrgb", "service"] if INSTALLED else [background_python(), "-m", "goxlrgb", "service"]


def entry(name, comment, command, folder):
    words = " ".join('"' + "".join("\\" + c if c in '"`$\\' else c for c in str(word)) + '"' for word in command)
    return (f"[Desktop Entry]\nType=Application\nName={name}\nComment={comment}\nPath={folder}\n"
            f"Exec={words}\nTerminal=false\n")


def target(file):
    """The program a .desktop file starts, or None."""
    try:
        lines = file.read_text(encoding="utf-8").splitlines()
        return next((Path(shlex.split(line[5:])[0]) for line in lines if line.startswith("Exec=")), None)
    except (OSError, ValueError, IndexError):
        return None


def originals(folder=FOLDER):
    """Startup entries that open a utility other than ours."""
    if not folder.is_dir():
        return []
    return [file for file in sorted(folder.glob("*.desktop"))
            if (program := target(file)) and program.name in ("goxlr-daemon", "goxlr-launcher") and program != CUSTOM]


def turn_on(folder=FOLDER, replace=False):
    """False if the original utility is in the way, and replace doesn't allow removing it."""
    if not CUSTOM.exists():
        raise ValueError(f"The custom utility is missing: {CUSTOM}")
    in_the_way = originals(folder)
    if in_the_way and not replace:
        return False
    for file in in_the_way:
        file.unlink()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / OURS).write_text(entry("GoXLRGB", "Light effects for the GoXLR",
                                     service_command(), ROOT), encoding="utf-8")
    (folder / UTILITY).write_text(entry("GoXLR Utility", "The custom one for GoXLRGB", [CUSTOM], CUSTOM.parent),
                                  encoding="utf-8")
    return True


def turn_off(folder=FOLDER):
    if folder / UTILITY not in originals(folder):
        (folder / UTILITY).unlink(missing_ok=True)
    (folder / OURS).unlink(missing_ok=True)


def is_on(folder=FOLDER):
    return (folder / OURS).exists()


def separately(command, folder):
    """Start a program that outlives this one."""
    process = subprocess.Popen(command, cwd=folder, start_new_session=True, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=process.wait, daemon=True).start()  # or it would stay in the process list after closing


def start_utility():
    if not CUSTOM.exists():
        raise ValueError(f"The custom utility is missing: {CUSTOM}")
    separately([str(CUSTOM)], CUSTOM.parent)


def open_address(address):
    try:
        separately(["xdg-open", address], "/")
    except OSError:
        print(f"Open this in your browser: {address}")
