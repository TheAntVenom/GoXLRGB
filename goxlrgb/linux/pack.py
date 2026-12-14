"""Packs everything into a .deb, for Ubuntu, Linux Mint, Debian and similar.

    python3 linux/pack.py      (from the goxlrgb folder, on Linux)

Build the custom utility first, with `cargo build --release` in the folder above. The package also works on newer
versions of Linux than the one it's built on, but not on older ones.
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT, REPO = HERE.parent, HERE.parent.parent
BUILD = ROOT / "build" / "deb"
PROGRAMS = ("goxlr-daemon", "goxlr-client", "goxlr-launcher", "goxlr-defaults")
sys.path.insert(0, str(ROOT))
from goxlrgb import VERSION  # noqa: E402


def put(source, to, mode=0o644):
    to = BUILD / to
    to.parent.mkdir(parents=True, exist_ok=True)
    data = source if isinstance(source, bytes) else source.read_bytes()
    if b"\0" not in data:
        data = data.replace(b"\r\n", b"\n")  # a script with Windows line endings doesn't run
    to.write_bytes(data)
    to.chmod(mode)
    if isinstance(source, Path):
        shutil.copystat(source, to)
        to.chmod(mode)


def needs(programs):
    """The packages the utility's programs use, as Debian's own tool finds them."""
    (BUILD / "debian").mkdir()
    (BUILD / "debian/control").write_text("Source: goxlrgb\n\nPackage: goxlrgb\nArchitecture: amd64\n")
    found = subprocess.run(["dpkg-shlibdeps", "-O", *programs], cwd=BUILD, check=True, capture_output=True, text=True).stdout
    shutil.rmtree(BUILD / "debian")
    return found.strip().partition("shlibs:Depends=")[2]


def main():
    shutil.rmtree(BUILD, ignore_errors=True)
    app = Path("opt/goxlrgb")
    for file in sorted((ROOT / "goxlrgb").rglob("*")):
        if file.is_file() and "__pycache__" not in file.parts and file.name != "startup.py":
            put(file, app / file.relative_to(ROOT))
    put(b"", app / "installed.txt")
    put(HERE / "goxlrgb-app", app / "goxlrgb-app", 0o755)
    programs = []
    for name in PROGRAMS:
        put(REPO / "target/release" / name, app / "custom-utility" / name, 0o755)
        programs.append(str(BUILD / app / "custom-utility" / name))
    subprocess.run(["strip", "--strip-unneeded", *programs], check=True)
    put(HERE / "goxlrgb", "usr/bin/goxlrgb", 0o755)
    put(HERE / "goxlrgb.desktop", "usr/share/applications/goxlrgb.desktop")
    put(ROOT / "docs/icon.png", "usr/share/icons/hicolor/256x256/apps/goxlrgb.png")
    # Not where the original utility puts its own copy, so both can be installed.
    put(REPO / "50-goxlr.rules", "usr/lib/udev/rules.d/50-goxlrgb.rules")
    put(ROOT / "LICENSE", "usr/share/doc/goxlrgb/copyright")
    put(REPO / "LICENSE", "usr/share/doc/goxlrgb/LICENSE-goxlr-utility")
    put(REPO / "LICENSE-3RD-PARTY", "usr/share/doc/goxlrgb/LICENSE-3RD-PARTY")
    depends = needs(programs)
    size = sum(file.stat().st_size for file in BUILD.rglob("*") if file.is_file()) // 1024
    control = f"""Package: goxlrgb
Version: {VERSION}
Section: sound
Priority: optional
Architecture: amd64
Depends: python3 (>= 3.10), xdg-utils, {depends}
Recommends: pipewire-pulse | pulseaudio
Installed-Size: {size}
Maintainer: TheAntVenom <noreply@github.com>
Homepage: https://github.com/TheAntVenom/GoXLRGB
Description: Live light effects for the full-size GoXLR
 A custom build of the GoXLR Utility, with the GoXLRGB app for choosing,
 adjusting and creating light effects. Unofficial and experimental.
"""
    put(control.encode(), "DEBIAN/control")
    put(HERE / "postinst", "DEBIAN/postinst", 0o755)
    put(HERE / "prerm", "DEBIAN/prerm", 0o755)
    for folder in (BUILD, *(f for f in BUILD.rglob("*") if f.is_dir())):
        folder.chmod(0o755)
    out = ROOT / f"goxlrgb_{VERSION}_amd64.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(BUILD), str(out)], check=True)
    assert re.search(r"libc6", depends), depends


if __name__ == "__main__":
    main()
