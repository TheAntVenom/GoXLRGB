"""GoXLRGB: live light effects for the GoXLR, played through the custom GoXLR Utility."""
import os
from pathlib import Path

VERSION = "0.9.3"
ROOT = Path(__file__).resolve().parent.parent
# When this code last changed, so the window can tell if a running service is out of date.
CODE = max(int(path.stat().st_mtime) for path in Path(__file__).parent.glob("*.py"))
# Installed, your effects and settings live outside the program's folder. Link.cs has the same rule.
INSTALLED = (ROOT / "installed.txt").exists()
DATA = Path(os.environ.get("GOXLRGB_DATA")
            or (Path(os.environ["LOCALAPPDATA"]) / "GoXLRGB" if INSTALLED else ROOT / "data"))
