"""Builds the Stream Deck plugin into GoXLRGB.streamDeckPlugin. Double-click that file to install it.

    python streamdeck/pack.py

Needs Pillow, for the icons. The plugin looks for GoXLRGB in this folder.
"""
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ID = "com.goxlrgb.lights"
BUILD = HERE / "build" / f"{ID}.sdPlugin"
OUT = ROOT / "GoXLRGB.streamDeckPlugin"
sys.path.insert(0, str(ROOT / "window"))
sys.path.insert(0, str(ROOT))
import icon  # noqa: E402
from goxlrgb import VERSION  # noqa: E402

# Each action: its name, what it does, and a white drawing for the list on a 20 by 20 grid.
LINE = "fill='none' stroke='#FFF' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'"
BARS = "".join(f"<rect x='{x}' y='{y}' width='3' height='{17 - y}' rx='1' fill='#FFF'/>" for x, y in ((2.5, 9), (6.5, 4), (10.5, 7), (14.5, 3)))
RAYS = "".join(f"<path d='M10 1.8 V3.6' {LINE} transform='rotate({45 * i} 10 10)'/>" for i in range(8))
ACTIONS = {
    "effect": ("Play effect", "Plays one of your effects", BARS),
    "power": ("Effects on/off", "Turns effects on or off", f"<path d='M6 5.5 A6.2 6.2 0 1 0 14 5.5 M10 2.5 V9.5' {LINE}/>"),
    "next": ("Next effect", "Goes to the next or previous effect", f"<path d='M4 5 L9 10 L4 15 M11 5 L16 10 L11 15' {LINE}/>"),
    "color": ("Color", "Changes the effect's color", f"<path d='M10 2.5 C13 6.5 15 8.8 15 12 A5 5 0 0 1 5 12 C5 8.8 7 6.5 10 2.5 Z' {LINE}/>"),
    "brightness": ("Brightness", "Makes effects brighter or dimmer", f"<circle cx='10' cy='10' r='3.4' fill='#FFF'/>{RAYS}"),
    "open": ("Open GoXLRGB", "Opens the GoXLRGB window", f"<rect x='2.5' y='4' width='15' height='12' rx='1.5' {LINE}/><path d='M2.5 7.5 H17.5' {LINE}/>"),
}


def manifest():
    return {
        "$schema": "https://schemas.elgato.com/streamdeck/plugins/manifest.json",
        "UUID": ID, "Name": "GoXLRGB", "Version": f"{VERSION}.0", "Author": "GoXLRGB", "SDKVersion": 2,
        "Description": "Live light effects for the GoXLR. Needs GoXLRGB and its custom GoXLR Utility.",
        "Icon": "images/plugin", "Category": "GoXLRGB", "CategoryIcon": "images/category", "CodePath": "GoXLRGBDeck.exe",
        "OS": [{"Platform": "windows", "MinimumVersion": "10"}], "Software": {"MinimumVersion": "6.4"},
        "Actions": [{
            "UUID": f"{ID}.{action}", "Name": name, "Tooltip": tip, "Icon": f"images/{action}",
            "States": [{"Image": "images/key", "TitleAlignment": "bottom"}], "Controllers": ["Keypad"],
            "PropertyInspectorPath": "settings.html", "SupportedInMultiActions": True,
        } for action, (name, tip, _) in ACTIONS.items()],
    }


def build():
    shutil.rmtree(BUILD.parent, ignore_errors=True)
    images = BUILD / "images"
    images.mkdir(parents=True)
    net = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319"
    subprocess.run([str(net / "csc.exe"), "/nologo", "/target:winexe", "/platform:anycpu", "/optimize+", "/codepage:65001",
                    f"/out:{BUILD / 'GoXLRGBDeck.exe'}", f"/win32icon:{ROOT / 'window' / 'icon.ico'}",
                    "/r:System.Web.Extensions.dll", "/r:System.Core.dll", str(HERE / "Plugin.cs"), str(ROOT / "window" / "Link.cs")], check=True)
    shutil.copy2(HERE / "settings.html", BUILD)
    (BUILD / "manifest.json").write_text(json.dumps(manifest(), indent=2), encoding="utf-8")
    (BUILD / "goxlrgb-folder.txt").write_text(str(ROOT), encoding="utf-8")  # an installer will write its own
    for action, (_, _, drawing) in ACTIONS.items():
        (images / f"{action}.svg").write_text(f"<svg xmlns='http://www.w3.org/2000/svg' width='20' height='20' viewBox='0 0 20 20'>{drawing}</svg>")
    (images / "category.svg").write_text(f"<svg xmlns='http://www.w3.org/2000/svg' width='28' height='28' viewBox='0 0 20 20'>{BARS}</svg>")
    for name, size in (("plugin", 256), ("key", 72)):
        icon.draw(size).save(images / f"{name}.png")
        icon.draw(size * 2).save(images / f"{name}@2x.png")


def pack(out=OUT):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as file:
        for path in sorted(BUILD.rglob("*")):
            if path.is_file():
                file.write(path, path.relative_to(BUILD.parent))


if __name__ == "__main__":
    build()
    pack()
    print(f"Packed {OUT}")
