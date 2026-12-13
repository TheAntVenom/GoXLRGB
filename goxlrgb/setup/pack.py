"""Packs everything into GoXLRGB-Setup.exe: one download that doesn't need Python or anything else.

    python setup/pack.py      (from the goxlrgb folder)

Needs, on the PC that packs it: Python 3.12 from python.org, Pillow, Visual Studio's C++ build tools (for Microsoft's
runtime files) and the custom utility in custom-utility/. Nothing is downloaded.
"""
import os
import py_compile
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = HERE / "build"
FILES = BUILD / "files"
OUT = ROOT / "GoXLRGB-Setup.exe"
PYTHON = Path(sys.base_prefix)
TAG = f"python{sys.version_info.major}{sys.version_info.minor}"
NET = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319"
sys.path[:0] = [str(ROOT), str(ROOT / "streamdeck")]
from goxlrgb import VERSION  # noqa: E402

# What the service uses, and what that needs. The rest of Python stays out.
PARTS = ("_ctypes.pyd", "_hashlib.pyd", "_multiprocessing.pyd", "_queue.pyd", "_socket.pyd", "select.pyd", "unicodedata.pyd",
         "libcrypto-3.dll", "libffi-8.dll")
NOT_NEEDED = {"__pycache__", "site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "pydoc_data",
              "distutils", "venv", "sqlite3"}
UTILITY = ("goxlr-daemon.exe", "goxlr-utility-ui.exe", "goxlr-client.exe", "goxlr-client-quiet.exe", "goxlr-launcher.exe",
           "goxlr-defaults.exe", "SAAPI64.dll", "nvdaControllerClient64.dll", "LICENSE", "LICENSE-3RD-PARTY")


def python_runtime(to):
    """A small Python that only looks in its own folder, like python.org's embeddable one."""
    to.mkdir(parents=True)
    for name in ("python.exe", "pythonw.exe", f"{TAG}.dll", "python3.dll", "LICENSE.txt"):
        shutil.copy2(PYTHON / name, to)
    for name in PARTS:
        shutil.copy2(PYTHON / "DLLs" / name, to)
    (to / f"{TAG}._pth").write_text(f"{TAG}.zip\n.\n..\n")
    compiled = BUILD / "module.pyc"
    with zipfile.ZipFile(to / f"{TAG}.zip", "w", zipfile.ZIP_DEFLATED) as file:
        for path in sorted((PYTHON / "Lib").rglob("*.py")):
            inside = path.relative_to(PYTHON / "Lib")
            if not NOT_NEEDED.intersection(inside.parts):
                py_compile.compile(str(path), str(compiled), f"{TAG}.zip/{inside.as_posix()}", doraise=True, optimize=0,
                                   invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
                file.write(compiled, inside.with_suffix(".pyc").as_posix())
    compiled.unlink()


def microsoft_runtime():
    """Microsoft's C++ files, which a clean Windows doesn't have. They may be passed on from this folder."""
    for base in (os.environ["ProgramFiles"], os.environ["ProgramFiles(x86)"]):
        found = sorted(Path(base).glob("Microsoft Visual Studio/*/*/VC/Redist/MSVC/*/x64/Microsoft.VC*.CRT"))
        if found:
            return [found[-1] / name for name in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")]
    raise SystemExit("Visual Studio's C++ redistributable files weren't found.")


def compile_setup(out, *extra):
    version = BUILD / "Version.cs"
    version.write_text(f'[assembly: System.Reflection.AssemblyVersion("{VERSION}.0")]\n')
    wpf = [f"/r:{NET / 'WPF' / (name + '.dll')}" for name in ("PresentationFramework", "PresentationCore", "WindowsBase")]
    subprocess.run([str(NET / "csc.exe"), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/codepage:65001", f"/out:{out}",
                    f"/win32icon:{ROOT / 'window' / 'icon.ico'}", f"/win32manifest:{HERE / 'setup.manifest'}",
                    f"/resource:{ROOT / 'window' / 'Window.xaml'},Window.xaml", f"/resource:{ROOT / 'window' / 'icon.ico'},icon.ico",
                    *extra, *wpf, "/r:System.Xaml.dll", "/r:System.Core.dll", "/r:System.Management.dll", "/r:System.IO.Compression.dll",
                    "/r:System.IO.Compression.FileSystem.dll", str(HERE / "Setup.cs"), str(version)], check=True)


def build():
    import pack as deck  # the Stream Deck plugin's packer
    shutil.rmtree(BUILD, ignore_errors=True)
    FILES.mkdir(parents=True)
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "window" / "build.ps1"),
                    "-Out", str(FILES / "GoXLRGB.exe")], check=True)
    deck.build()
    deck.pack(FILES / "GoXLRGB.streamDeckPlugin")
    python_runtime(FILES / "python")
    (FILES / "goxlrgb").mkdir()
    for path in (ROOT / "goxlrgb").glob("*.py"):
        shutil.copy2(path, FILES / "goxlrgb")
    (FILES / "custom-utility").mkdir()
    for name in UTILITY:
        shutil.copy2(ROOT / "custom-utility" / name, FILES / "custom-utility")
    for path in microsoft_runtime():
        shutil.copy2(path, FILES / "custom-utility")
        if path.name.startswith("vcruntime"):
            shutil.copy2(path, FILES / "python")
    shutil.copy2(ROOT / "rgb.cmd", FILES)
    shutil.copy2(ROOT / "LICENSE", FILES)
    shutil.copy2(ROOT / "LICENSES-BUNDLED.md", FILES)
    (FILES / "installed.txt").write_text(f"GoXLRGB {VERSION}. This file tells GoXLRGB that it's installed, so please keep it.\n")
    compile_setup(FILES / "Uninstall.exe")


def pack():
    payload = BUILD / "payload.zip"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as file:
        for path in sorted(FILES.rglob("*")):
            if path.is_file():
                file.write(path, path.relative_to(FILES))
    compile_setup(OUT, f"/resource:{payload},payload.zip")


if __name__ == "__main__":
    build()
    pack()
    print(f"Packed {OUT} ({OUT.stat().st_size / 1e6:.0f} MB)")
