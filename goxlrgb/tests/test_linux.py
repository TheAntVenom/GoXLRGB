"""Checks the web page, and how GoXLRGB starts on Linux, against a fake utility and folder. The page also runs on Windows
here, but only for these tests."""
import http.client
import json
import os
import signal
import subprocess
import sys
import threading
import types
import unittest
from unittest import mock

from goxlrgb import ROOT, WINDOWS, page, service, startup_linux
from goxlrgb.settings import Settings
from test_goxlrgb import FakeUtility, Folder, pipe_name, wait_for

ORIGINAL = "[Desktop Entry]\nType=Application\nName=GoXLR Utility\nExec=/usr/bin/goxlr-daemon\n"


class PageTests(Folder):
    def setUp(self):
        super().setUp()
        self.fake = FakeUtility()
        self.addCleanup(self.fake.stop)
        settings = Settings(self.folder / "settings.json")
        self.service = service.Service(settings, self.fake.server_port, retry=0.2)
        thread = threading.Thread(target=self.service.run, daemon=True)
        thread.start()
        self.startup = types.SimpleNamespace(CUSTOM=self.folder, is_on=lambda: False, originals=list, start_utility=mock.Mock(),
                                             turn_on=mock.Mock(), turn_off=mock.Mock())
        with mock.patch.object(page, "key", lambda: b"test"):
            self.page = page.Page(self.service, 0, self.startup)
        self.addCleanup(lambda: (self.service.answer({"command": "quit"}), thread.join(5), self.page.shutdown(), self.page.server_close()))

    def request(self, method, path, data=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.page.server_port, timeout=5)
        self.addCleanup(connection.close)
        headers = {"Content-Type": "application/json", "X-GoXLRGB-Key": self.page.key, **{k.replace("_", "-"): v for k, v in headers.items()}}
        connection.request(method, path, None if data is None else json.dumps(data), headers)
        return connection.getresponse()

    def live(self):
        stream = self.request("POST", "/live", {})
        first = json.loads(stream.readline())
        return stream, first

    def ask(self, session, command, **details):
        return json.loads(self.request("POST", "/ask", {"session": session, "command": command, **details}).read())

    def test_shows_and_changes(self):
        stream, first = self.live()
        self.assertTrue(first["creator"]["looks"])
        self.assertIn("effects", json.loads(stream.readline())["look"])
        reply = self.ask(first["session"], "set", change={"effect": "fire", "playing": True})
        self.assertEqual((reply["effect"], reply["playing"]), ("fire", True))
        wait_for(lambda: self.fake.frames)
        wait_for(lambda: json.loads(stream.readline()).get("status", {}).get("frame"))
        self.assertIn("error", self.ask(first["session"], "set", change={"speed": 99}))
        for command in ("quit", "hold", "page"):
            self.assertIn("error", self.ask(first["session"], command))
        self.assertFalse(self.service.quitting)

    def test_closing_the_page_ends_its_preview(self):
        stream, first = self.live()
        design = {"name": "", "layers": [{"look": "solid", "lights": ["Cough"], "colors": ["FF0000"]}]}
        self.assertEqual(self.ask(first["session"], "preview", design=design, keys=[1], paused=False), {})
        wait_for(lambda: self.fake.frames and self.fake.frames[-1][1] and self.fake.frames[-1][1]["buttons"]["Cough"] == "FF0000")
        stream.close()
        wait_for(lambda: self.service.preview is None and not self.page.sessions)

    def test_needs_the_key(self):
        for path in ("/live", "/ask"):
            self.assertEqual(self.request("POST", path, {}, X_GoXLRGB_Key="wrong").status, 403)
            self.assertEqual(self.request("POST", path, {}, X_GoXLRGB_Key="").status, 403)
        code = self.page.invite().partition("#")[2]
        self.assertEqual(self.request("POST", "/open", {"code": "wrong"}).status, 403)
        self.assertEqual(json.loads(self.request("POST", "/open", {"code": code}).read())["key"], self.page.key)
        self.assertEqual(self.request("POST", "/open", {"code": code}).status, 403)  # only once

    def test_refuses_other_websites(self):
        for headers in ({"Host": "evil.example"}, {"Host": f"evil.example:{self.page.server_port}"}, {"Origin": "https://evil.example"},
                        {"Origin": "null"}, {"Content_Type": "text/plain"}):
            self.assertEqual(self.request("POST", "/live", {}, **headers).status, 403, headers)
        self.assertEqual(self.request("GET", "/", Host="evil.example").status, 403)

    def test_only_shows_its_own_files(self):
        for path in page.FILES:
            self.assertEqual(self.request("GET", path).status, 200, path)
        for path in ("/../service.py", "/key", "/web/index.html", "//etc/passwd", "/%2e%2e/service.py"):
            self.assertEqual(self.request("GET", path).status, 404, path)
        self.assertIn("default-src 'none'", self.request("GET", "/").headers["Content-Security-Policy"])

    def test_startup_and_the_utility(self):
        _, first = self.live()
        self.assertEqual(self.ask(first["session"], "startup", on=True), {"on": False, "in_the_way": False})
        self.startup.turn_on.assert_called_once_with(replace=False)
        self.ask(first["session"], "startup", on=True, replace=True)
        self.startup.turn_on.assert_called_with(replace=True)
        self.ask(first["session"], "startup", on=False)
        self.startup.turn_off.assert_called_once_with()
        self.assertEqual(self.ask(first["session"], "utility"), {})
        self.startup.start_utility.assert_called_once_with()


@unittest.skipIf(WINDOWS, "only for Linux")
class LinuxTests(Folder):
    def custom(self):
        program = self.folder / "goxlr-daemon"
        program.touch()
        patch = mock.patch.object(startup_linux, "CUSTOM", program)
        patch.start()
        self.addCleanup(patch.stop)
        return program

    def test_only_removes_the_original_when_allowed(self):
        custom, starts = self.custom(), self.folder / "autostart"
        starts.mkdir()
        (starts / startup_linux.UTILITY).write_text(ORIGINAL)
        (starts / "other.desktop").write_text("[Desktop Entry]\nExec=/usr/bin/other\n")
        self.assertFalse(startup_linux.turn_on(starts))
        self.assertFalse(startup_linux.is_on(starts))
        self.assertTrue(startup_linux.turn_on(starts, replace=True))
        self.assertEqual(startup_linux.target(starts / startup_linux.UTILITY), custom)
        self.assertEqual(startup_linux.originals(starts), [])
        self.assertTrue(startup_linux.turn_on(starts))  # ours isn't in the way
        startup_linux.turn_off(starts)
        startup_linux.turn_off(starts)
        self.assertEqual([file.name for file in starts.iterdir()], ["other.desktop"])

    def test_turning_off_leaves_the_original_alone(self):
        self.custom()
        starts = self.folder / "autostart"
        startup_linux.turn_on(starts)
        (starts / startup_linux.UTILITY).write_text(ORIGINAL)  # it put itself back
        startup_linux.turn_off(starts)
        self.assertEqual([file.name for file in starts.iterdir()], [startup_linux.UTILITY])

    def test_recovers_from_a_killed_service(self):
        pipe = pipe_name("test-killed")
        env = {**os.environ, "GOXLRGB_PIPE": pipe, "GOXLRGB_DATA": str(self.folder), "GOXLRGB_PORT": "1", "GOXLRGB_PAGE_PORT": "0"}

        def run():
            process = subprocess.Popen([sys.executable, "-m", "goxlrgb", "service"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL)
            self.addCleanup(lambda: (process.kill(), process.wait()))
            return process

        key = mock.patch.object(service, "key", lambda: (self.folder / "key").read_bytes())
        with key:
            first = run()
            wait_for(lambda: service.connect(pipe)).close()
            second = run()
            self.assertEqual(second.wait(5), 1)  # only one at a time
            first.kill()
            first.wait()
            self.assertIsNone(service.connect(pipe))  # its socket file is still there
            third = run()
            wait_for(lambda: service.connect(pipe)).close()
            self.assertEqual((self.folder / "key").stat().st_mode & 0o777, 0o600)
            third.send_signal(signal.SIGTERM)
            self.assertEqual(third.wait(5), 0)


if __name__ == "__main__":
    unittest.main()
