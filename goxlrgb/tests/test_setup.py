"""Installs, updates, uses and removes GoXLRGB, all inside a temporary folder. Never contacts the real utility, changes the
registry, or touches a real startup or Start menu folder. Packs the setup first."""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
import zipfile

from goxlrgb import ROOT, VERSION
from test_goxlrgb import FakeUtility, Folder, wait_for

SETUP = ROOT / "GoXLRGB-Setup.exe"
SYSTEM = os.environ["SYSTEMROOT"]
CSC = rf"{SYSTEM}\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
# Stands in for the original utility: it only listens for the request to quit.
DAEMON = """using System; using System.IO; using System.Net;
class P { static void Main(string[] a) { var l = new HttpListener(); l.Prefixes.Add("http://127.0.0.1:" + a[0] + "/"); l.Start();
  while (true) { var c = l.GetContext(); string s = new StreamReader(c.Request.InputStream).ReadToEnd(); c.Response.Close(); if (s.Contains("StopDaemon")) return; } } }"""


class SetupTests(Folder):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, str(ROOT / "setup" / "pack.py")], check=True, stdout=subprocess.DEVNULL)

    def setUp(self):
        super().setUp()
        self.fake = FakeUtility()
        self.addCleanup(self.fake.stop)
        self.program = self.folder / "LocalApplicationData" / "Programs" / "GoXLRGB"
        self.startup = self.folder / "Startup"
        self.data = self.folder / "LocalApplicationData" / "GoXLRGB"
        self.startup.mkdir()
        # No Python on this path, like a PC that never had it.
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")} | {
            "PATH": rf"{SYSTEM}\System32;{SYSTEM};{SYSTEM}\System32\WindowsPowerShell\v1.0", "GOXLRGB_SETUP_TEST": str(self.folder),
            "GOXLRGB_DATA": str(self.data), "GOXLRGB_PORT": str(self.fake.server_port), "GOXLRGB_STARTUP": str(self.startup),
            "GOXLRGB_PIPE": rf"\\.\pipe\GoXLRGB-test-setup-{os.getpid()}", "GOXLRGB_TEST": "1"}
        self.addCleanup(lambda: (self.program / "rgb.cmd").exists() and self.rgb("quit") and time.sleep(1))

    def setup(self, *arguments, code=0):
        result = subprocess.run([str(SETUP), "/quiet", *arguments], env=self.env, timeout=90).returncode
        error = self.folder / "error.txt"
        self.assertEqual(result, code, error.read_text() if error.exists() else "")

    def uninstall(self, *arguments):
        subprocess.run([str(self.program / "Uninstall.exe"), "/quiet", *arguments], env=self.env, timeout=30, check=True)
        wait_for(lambda: not (self.folder / "registry.txt").exists(), 30)
        time.sleep(1)
        self.assertFalse((self.folder / "error.txt").exists() and (self.folder / "error.txt").read_text())

    def rgb(self, *arguments):
        return subprocess.run([str(self.program / "rgb.cmd"), *arguments], env=self.env, capture_output=True, text=True)

    def target(self, link):
        script = "(New-Object -ComObject WScript.Shell).CreateShortcut($env:L).TargetPath"
        return subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, "L": str(link)},
                              capture_output=True, text=True).stdout.strip().lower()

    def link(self, name, target):
        script = "$l = (New-Object -ComObject WScript.Shell).CreateShortcut($env:L); $l.TargetPath = $env:T; $l.Save()"
        subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, "L": str(self.startup / name), "T": str(target)}, check=True)

    def test_install_use_update_and_remove(self):
        original = self.folder / "original" / "goxlr-daemon.exe"
        original.parent.mkdir()
        (self.folder / "p.cs").write_text(DAEMON)
        subprocess.run([CSC, "/nologo", f"/out:{original}", str(self.folder / "p.cs")], check=True)
        self.link("GoXLR Utility.lnk", original)
        port = str(self.fake.server_port + 1 if self.fake.server_port < 65000 else 40000)
        running = subprocess.Popen([str(original), port])
        self.addCleanup(running.wait)
        self.addCleanup(running.kill)

        # The original is asked to quit, then everything is put in place.
        self.env["GOXLRGB_PORT"] = port
        self.setup("/startup")
        self.assertEqual(running.wait(1), 0)
        self.env["GOXLRGB_PORT"] = str(self.fake.server_port)
        built = ROOT / "setup" / "build" / "files"
        for path in built.rglob("*"):
            if path.is_file() and path.suffix != ".streamDeckPlugin":
                self.assertEqual((self.program / path.relative_to(built)).read_bytes(), path.read_bytes(), path)
        with zipfile.ZipFile(self.program / "GoXLRGB.streamDeckPlugin") as plugin:
            self.assertEqual(plugin.read("com.goxlrgb.lights.sdPlugin/goxlrgb-folder.txt").decode(), str(self.program))
        self.assertEqual(self.target(self.startup / "GoXLR Utility.lnk"), str(self.program / "custom-utility" / "goxlr-daemon.exe").lower())
        self.assertEqual(self.target(self.startup / "GoXLRGB.lnk"), str(self.program / "python" / "pythonw.exe").lower())
        self.assertEqual(self.target(self.folder / "Programs" / "GoXLRGB.lnk"), str(self.program / "GoXLRGB.exe").lower())
        self.assertIn(f"DisplayVersion={VERSION}", (self.folder / "registry.txt").read_text())

        # It works with its own Python: the window starts the service, which plays an effect.
        window = subprocess.Popen([str(self.program / "GoXLRGB.exe")], env=self.env)
        self.addCleanup(window.wait)
        self.addCleanup(window.kill)
        wait_for(lambda: self.rgb("status").stdout.startswith("Stopped"), 20)
        self.assertIn("Playing", self.rgb("play", "fire", "--color", "blue").stdout)
        wait_for(lambda: self.fake.frames)
        (self.data / "effects.json").write_text("{}")

        # Updating closes what's running, removes what the new version doesn't have, and keeps your things.
        (self.program / "goxlrgb" / "gone.py").write_text("")
        with open(self.program / "installed-files.txt", "a") as file:
            file.write("goxlrgb\\gone.py\n")
        (self.program / "mine.txt").write_text("not part of it")
        self.setup()
        self.assertIsNotNone(window.poll())
        self.assertIn("isn't running", self.rgb("status").stdout)
        self.assertFalse((self.program / "goxlrgb" / "gone.py").exists())
        self.assertEqual(json.loads((self.data / "settings.json").read_text())["effect"], "fire")
        self.assertIn("Playing", self.rgb("play").stdout)

        # Removing takes only what was installed, and goes back to the original.
        self.uninstall()
        self.assertEqual([p.name for p in self.program.iterdir()], ["mine.txt"])
        self.assertTrue((self.data / "effects.json").exists())
        self.assertEqual([p.name for p in self.startup.iterdir()], ["GoXLR Utility.lnk"])
        self.assertEqual(self.target(self.startup / "GoXLR Utility.lnk"), str(original).lower())
        self.assertFalse((self.folder / "Programs" / "GoXLRGB.lnk").exists())

        self.setup()
        self.assertEqual(self.target(self.startup / "GoXLR Utility.lnk"), str(original).lower())  # only changed when asked
        (self.program / "mine.txt").unlink()
        self.uninstall("/delete-data", "/no-original")
        self.assertFalse(self.program.exists())
        self.assertFalse(self.data.exists())
        self.assertEqual(self.target(self.startup / "GoXLR Utility.lnk"), str(original).lower())

    def drive(self, process):
        """Work a window like a person would, with the same driver as the app's tests."""
        driver = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "window" / "drive.ps1"),
                                   "-Id", str(process), "-Pictures", str(ROOT / "build")],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        self.addCleanup(lambda: (driver.stdin.close(), driver.stdout.close(), driver.wait()))

        def do(verb, name="", value=""):
            driver.stdin.write(f"{verb}|{name}|{value}\n")
            driver.stdin.flush()
            answer = driver.stdout.readline().strip()
            self.assertFalse(answer.startswith("failed") or not answer, (verb, name, answer))
            return answer
        return do

    def test_windows(self):
        original = self.folder / "original" / "goxlr-daemon.exe"
        original.parent.mkdir()
        original.write_bytes(b"")
        (self.folder / "ApplicationData" / "Elgato" / "StreamDeck" / "Plugins" / "com.goxlrgb.lights.sdPlugin").mkdir(parents=True)
        setup = subprocess.Popen([str(SETUP)], env=self.env)
        self.addCleanup(setup.wait)
        self.addCleanup(setup.kill)
        do = self.drive(setup.pid)
        self.assertEqual(do("checked", "Start with Windows"), "On")
        do("picture", "setup")
        do("click", "Install")
        wait_for(lambda: (self.folder / "registry.txt").exists(), 40)
        wait_for(lambda: do("read", "Open GoXLRGB"), 20)
        do("picture", "setup-done")
        do("click", "Close")
        self.assertEqual(setup.wait(10), 0)
        self.assertTrue((self.startup / "GoXLRGB.lnk").exists())

        subprocess.run([str(self.program / "Uninstall.exe")], env=self.env, check=True)
        find = "(Get-Process GoXLRGB-uninstall -ErrorAction SilentlyContinue).Id"
        pid = wait_for(lambda: subprocess.run(["powershell", "-NoProfile", "-Command", find], capture_output=True, text=True).stdout.strip())
        do = self.drive(pid)
        do("picture", "uninstall")
        do("toggle", "Go back to the original GoXLR Utility")
        do("click", "Remove")
        wait_for(lambda: do("read", "GoXLRGB is gone"), 30)
        do("click", "Close")
        self.assertFalse(self.program.exists())
        self.assertEqual(list(self.startup.iterdir()), [])
        time.sleep(1)

    def test_needs_the_driver(self):
        (self.folder / "no-driver").write_text("")
        self.setup(code=2)
        self.assertIn("driver isn't installed", (self.folder / "error.txt").read_text())
        self.assertFalse(self.program.exists())


if __name__ == "__main__":
    unittest.main()
