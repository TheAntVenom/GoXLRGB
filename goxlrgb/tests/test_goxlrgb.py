"""Checks the GoXLRGB service against a fake utility, pipe and folder. Never contacts the real ones."""
import copy
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from multiprocessing.connection import Listener
from pathlib import Path

from goxlrgb import ROOT, WINDOWS, service, startup
from goxlrgb.effects import BUTTONS, make
from goxlrgb.settings import PLAYABLE, Settings
from goxlrgb.utility import find_lit

TEMP = ROOT / "build"
TEMP.mkdir(exist_ok=True)
MIXER = {
    "hardware": {"device_type": "Full", "versions": {"firmware": [1, 5, 1, 901]}},
    "fader_status": {f: {"mute_state": "Unmuted", "channel": c}
                     for f, c in zip("ABCD", ("Mic", "Chat", "Game", "Music"))},
    "levels": {"volumes": {"Mic": 255, "Chat": 200, "Game": 100, "Music": 0}},
    "cough_button": {"state": "Unmuted"},
    "lighting": {"buttons": {b: {"colours": {"colour_one": "0000FF"}} for b in BUTTONS}},
}


def pipe_name(name):
    name = f"GoXLRGB-{name}-{os.getpid()}"
    return rf"\\.\pipe\{name}" if WINDOWS else f"/tmp/{name}.sock"


class FakeUtility(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.frames, self.feeds, self.custom, self.error = [], [], True, None
        self.mixers = {"FAKE": copy.deepcopy(MIXER)}
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, request, client_address):
        pass  # a service that closed abruptly

    def patch(self, path, value=0):
        body = json.dumps({"data": {"Patch": [{"op": "replace", "path": path, "value": value}]}}).encode()
        for feed in self.feeds:
            feed.write(b"\x81\x7e" + struct.pack(">H", len(body)) + body)

    def mute(self, fader, state):
        self.mixers["FAKE"]["fader_status"][fader]["mute_state"] = state
        self.patch(f"/mixers/FAKE/fader_status/{fader}/mute_state")

    def stop(self):
        self.shutdown()
        self.server_close()
        for feed in self.feeds:
            try:
                feed.write(b"\x88\x00")
            except OSError:
                pass  # already gone
        self.stopped = True


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    timeout = 1  # drops idle connections, like the real one

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(101)
        self.end_headers()
        self.server.feeds.append(self.wfile)
        while not getattr(self.server, "stopped", False):
            time.sleep(0.05)
        self.close_connection = True

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if getattr(self.server, "stopped", False):
            self.close_connection = True
            return
        code, reply = 200, "Ok"
        if data == "GetStatus":
            reply = {"Status": {"mixers": self.server.mixers}}
        elif not self.server.custom:
            code, reply = 400, "unknown"
        elif self.server.error and data["SetLiveLighting"][1] is not None:
            reply = {"Error": self.server.error}
        elif data["SetLiveLighting"][1] != {}:
            self.server.frames.append((time.perf_counter(), data["SetLiveLighting"][1]))
        body = json.dumps(reply).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def wait_for(check, seconds=10):  # Windows takes 2 seconds to refuse a connection
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        if result := check():
            return result
        time.sleep(0.02)
    raise AssertionError("timed out")


class Folder(unittest.TestCase):
    def setUp(self):
        TEMP.mkdir(parents=True, exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir=TEMP)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


class ServiceTests(Folder):
    def setUp(self):
        super().setUp()
        self.fake = FakeUtility()
        self.start()

    def start(self, port=None):
        self.settings = Settings(self.folder / "settings.json")
        self.service = service.Service(self.settings, port or self.fake.server_port, retry=0.2)
        self.thread = threading.Thread(target=self.service.run, daemon=True)
        self.thread.start()
        self.addCleanup(self.quit)

    def quit(self):
        self.service.answer({"command": "quit"})
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def set(self, **change):
        return self.service.answer({"command": "set", "change": change})

    def state(self, text):
        wait_for(lambda: text in self.service.state)

    def button(self, name):
        return self.fake.frames[-1][1]["buttons"][name]

    def test_plays_switches_and_stops(self):
        self.assertEqual(self.fake.frames, [])
        for effect in PLAYABLE:
            self.set(playing=True, effect=effect)
            before = len(self.fake.frames)
            wait_for(lambda: len(self.fake.frames) > before + 10)
        self.state("playing")
        self.set(playing=False)
        self.state("stopped")
        self.assertIsNone(self.fake.frames[-1][1])
        count = len(self.fake.frames)
        time.sleep(0.3)
        self.assertEqual(len(self.fake.frames), count)

    def test_steady_rate(self):
        self.set(updates=30, playing=True, effect="flicker")
        wait_for(lambda: len(self.fake.frames) > 5)
        before = len(self.fake.frames)
        time.sleep(2)
        self.assertTrue(52 <= len(self.fake.frames) - before <= 63, len(self.fake.frames) - before)

    def test_fewer_updates_keep_the_effect_at_the_same_speed(self):
        class Clock:  # an effect that only remembers how far it got
            speed, at = 1, 0

            def frame(self, seconds):
                self.at = seconds
                return make("flicker").frame(0)
        clock, original = Clock(), service.make
        service.make = lambda name, color=None: clock if name == "wave" else original(name, color)
        self.addCleanup(setattr, service, "make", original)
        service.main_color.cache_clear()
        self.addCleanup(service.main_color.cache_clear)
        self.set(playing=True, effect="wave")
        for rate in (30, 10, 5):
            self.set(updates=rate)
            time.sleep(0.4)
            count, at, start = len(self.fake.frames), clock.at, time.perf_counter()
            time.sleep(2)
            passed = time.perf_counter() - start
            self.assertAlmostEqual((len(self.fake.frames) - count) / passed, rate, delta=1.5)
            self.assertAlmostEqual((clock.at - at) / passed, 1, delta=0.15)
        with self.assertRaises(ValueError):
            self.set(updates=31)

    def test_mute_looks(self):
        self.set(playing=True, effect="flicker", color="green")
        self.state("playing")
        self.fake.mute("A", "MutedToX")
        wait_for(lambda: self.button("Fader1Mute").startswith("0000"))  # the profile's blue
        self.assertFalse(self.button("Fader2Mute").startswith("0000"))
        self.assertTrue(self.fake.frames[-1][1]["cover_lit_buttons"])

        self.set(mutes="cover")
        wait_for(lambda: not self.button("Fader1Mute").startswith("0000"))
        self.set(mutes="normal")
        wait_for(lambda: self.fake.frames[-1][1]["cover_lit_buttons"] is False)

        self.set(mutes="join", color="blue")  # blue on blue would be invisible, so it's white
        wait_for(lambda: len(set(self.button("Fader1Mute")[i:i + 2] for i in (0, 2, 4))) == 1)
        self.fake.mute("A", "Unmuted")
        wait_for(lambda: self.button("Fader1Mute").startswith("00"))

    def test_recovers_when_the_utility_comes_back(self):
        port = self.fake.server_port
        self.set(playing=True, effect="wave")
        self.state("playing")
        self.fake.stop()
        self.state("waiting")
        self.fake = FakeUtility(port)
        self.state("playing")

    def test_waits_through_sleep_unplugging_and_the_wrong_utility(self):
        self.set(playing=True, effect="snake")
        self.state("playing")
        self.fake.error = "Live lighting is paused"
        self.state("paused")
        feeds = len(self.fake.feeds)
        time.sleep(0.7)  # a few tries
        self.assertEqual(len(self.fake.feeds), feeds)
        self.fake.error = None
        wait_for(lambda: self.service.state == "playing")
        mixer = self.fake.mixers.pop("FAKE")
        self.fake.patch("/mixers/FAKE")
        self.state("No full-size GoXLR")
        self.fake.mixers["FAKE"] = mixer
        wait_for(lambda: self.service.state == "playing")
        self.fake.custom = False
        self.state("isn't the custom one")

    def test_untested_firmware_needs_a_yes(self):
        self.fake.mixers["FAKE"]["hardware"]["versions"]["firmware"] = [1, 4, 2, None]
        self.set(playing=True)
        self.state("Untested firmware 1.4.2")
        self.assertEqual(self.fake.frames, [])
        status = self.service.answer({"command": "status"})
        self.assertEqual((status["firmware"], status["untested"]), ("1.4.2", False))  # nothing's running yet
        for bad in (5, "", "1.4; rm", "1" * 40):
            with self.assertRaises(ValueError):
                self.set(firmware=bad)
        self.set(firmware="1.4.2")
        self.state("playing")
        wait_for(lambda: self.fake.frames)
        self.assertTrue(self.service.answer({"command": "status"})["untested"])
        self.assertEqual(Settings(self.settings.path).values["firmware"], ["1.4.2"])  # only asked once

    def test_brightness(self):
        self.set(playing=True, effect="mash", brightness=10)
        wait_for(lambda: len(self.fake.frames) > 5)
        frame = self.fake.frames[-1][1]
        colors = [c for strip in frame["faders"].values() for c in strip] + list(frame["buttons"].values())
        self.assertLessEqual(max(int(c[i:i + 2], 16) for c in colors for i in (0, 2, 4)), 36)  # 26, and up to 10 more to keep its mix

    def test_pipe_commands_and_hold(self):
        name = pipe_name("test")
        listener = Listener(name, service.KIND, authkey=b"test")
        threading.Thread(target=self.service.serve, args=(listener,), daemon=True).start()
        client = lambda: service.Client(name, service.KIND, authkey=b"test")
        with client() as pipe:
            self.assertIn("error", service.ask(pipe, "set", change={"effect": "nope"}))
            self.assertIn("error", service.ask(pipe, "set", change={"speed": 99}))
            self.assertIn("error", service.ask(pipe, "explode"))
            self.assertEqual(service.ask(pipe, "set", change={"playing": True})["effect"], "flicker")
            self.state("playing")
            with client() as other:
                service.ask(other, "hold")
                self.assertIsNone(self.fake.frames[-1][1])
                count = len(self.fake.frames)
                time.sleep(0.2)
                self.assertEqual(len(self.fake.frames), count)
                self.assertIn("paused", service.ask(pipe, "status")["state"])
            self.state("playing")  # carries on as soon as the other program is gone
        with self.assertRaises(service.AuthenticationError):
            service.Client(name, service.KIND, authkey=b"wrong")


    def test_what_the_window_needs(self):
        look = self.service.answer({"command": "look"})
        self.assertEqual({e["name"] for e in look["effects"]}, set(PLAYABLE))
        self.assertTrue(all(len(e["sample"]) == 8 for e in look["effects"]))
        status = lambda: self.service.answer({"command": "status", "frame": True})
        self.assertIsNone(status()["frame"])
        self.set(playing=True, effect="fire", color="blue")
        wait_for(lambda: status()["frame"])
        self.assertEqual(status()["channels"]["B"], "Chat")
        self.assertEqual(status()["hex"], "001FFF")
        self.fake.patch("/mixers/FAKE/levels/volumes/Chat", 42)
        wait_for(lambda: status()["volumes"]["Chat"] == 42)

    def test_game(self):
        name = pipe_name("test-game")
        listener = Listener(name, service.KIND, authkey=b"test")
        threading.Thread(target=self.service.serve, args=(listener,), daemon=True).start()
        with service.Client(name, service.KIND, authkey=b"test") as pipe:
            self.assertEqual(service.ask(pipe, "game", on=True)["game"]["score"], 0)
            self.state("playing")
            for key in ("right", "nonsense"):
                service.ask(pipe, "key", key=key)
            wait_for(lambda: self.service.game.direction == "right")
            self.service.answer({"command": "key", "key": "quit"})  # not from the player
            self.assertIsNotNone(self.service.game)
        self.state("stopped")  # hanging up ends it, and nothing was playing before
        self.assertIsNone(self.service.game)
        self.assertIsNone(self.fake.frames[-1][1])


class SettingsTests(Folder):
    def test_remembers_each_effect(self):
        path = self.folder / "settings.json"
        settings = Settings(path)
        settings.update({"playing": True, "effect": "fire", "color": "blue", "speed": 2})
        settings.update({"effect": "flicker", "color": "#ff8800"})
        self.assertEqual(Settings(path).values, settings.values)
        self.assertEqual(Settings(path).now()["color"], "#ff8800")
        settings.update({"effect": "fire"})
        self.assertEqual((settings.now()["color"], settings.now()["speed"]), ("blue", 2))
        settings.update({"color": "default"})
        self.assertIsNone(settings.now()["color"])
        for bad in ({"color": "bluish"}, {"effect": "wave", "color": "red"}, {"brightness": 0},
                    {"speed": True}, {"mutes": "x"}, {"other": 1}):
            with self.assertRaises(ValueError):
                settings.update(bad)
        self.assertEqual(Settings(path).values, settings.values)

    def test_survives_a_damaged_file(self):
        path = self.folder / "settings.json"
        for text in ("", "[]", "null", "{", '{"effect": [], "colors": 3, "speeds": {"fire": "x"}}'):
            path.write_text(text)
            self.assertEqual(Settings(path).now()["effect"], "flicker")
        path.write_text('{"playing": true, "effect": "wave", "brightness": 999, "colors": {"fire": "red"}}')
        values = Settings(path).values
        self.assertEqual((values["playing"], values["effect"], values["brightness"], values["colors"]),
                         (True, "wave", 100, {"fire": "red"}))


class DrawingTests(unittest.TestCase):
    def test_mutes_never_blend_in(self):
        for effect, color in (("flicker", None), ("flicker", "red"), ("flicker", "silver"),
                              ("fire", None), ("snake", None), ("wave", None)):
            background = service.main_color(effect, color)
            for profile in ((1, 0, 0), (1, 0.07, 0), (1, 1, 1), (0, 0, 0), (0, 0, 1)):
                chosen = service.mute_color(profile, background)
                self.assertGreater(service.math.dist(chosen, background), 0.6, (effect, color, profile))

    def test_lit_buttons_take_your_color_and_strength(self):
        effect, lit = make("flicker").frame(1), {"Cough": ((0, 0, 1), False)}
        effect["buttons"]["Cough"] = "FF8040"  # bright enough that lit() leaves it alone
        under = service.to_rgb(effect["buttons"]["Cough"])

        def cough(color, strength):
            frame = service.finish(json.loads(json.dumps(effect)), "join", lit, (1, 0.3, 0), 100, 0, color, strength)
            return service.to_rgb(frame["buttons"]["Cough"])
        full, half = cough("00FF80", 100), cough("00FF80", 50)
        self.assertEqual(full[0], 0)
        self.assertAlmostEqual(full[2] / full[1], 0.5, delta=0.02)  # exactly the color chosen
        for part, a, b in zip(half, under, full):
            self.assertAlmostEqual(part, (a + b) / 2, delta=0.01)
        for part, a in zip(cough("000000", 50), under):
            self.assertAlmostEqual(part, a / 2, delta=0.01)


    def test_selected_buttons_are_lit(self):
        mixer = copy.deepcopy(MIXER)
        one = {"colours": {"colour_one": "00FF00"}}
        pad = {"is_playing": False, "is_recording": False}
        mixer["lighting"]["sampler"] = {f"SamplerSelect{b}": one for b in "ABC"}
        mixer["effects"] = {"is_enabled": True, "active_preset": "Preset3", "current": {
            "megaphone": {"is_enabled": False}, "robot": {"is_enabled": True}, "hard_tune": {"is_enabled": False}}}
        mixer["sampler"] = {"active_bank": "B", "clear_active": False,
                            "banks": {"B": {"TopLeft": {**pad, "is_playing": True}, "TopRight": pad}}}
        self.assertEqual(set(find_lit(mixer)), {"EffectSelect3", "EffectFx", "EffectRobot", "SamplerSelectB", "SamplerTopLeft"})

    def test_lit_settings_belong_to_each_effect(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as folder:
            settings = Settings(Path(folder) / "settings.json")
            settings.update({"effect": "fire", "lit_color": "#00ff80", "lit_strength": 40})
            settings.update({"effect": "wave"})
            self.assertEqual((settings.now()["lit_color"], settings.now()["lit_strength"]), ("", 100))
            settings = Settings(settings.path)
            settings.update({"effect": "fire"})
            self.assertEqual((settings.now()["lit_color"], settings.now()["lit_strength"]), ("00FF80", 40))
            settings.update({"lit_color": "default"})
            self.assertEqual(settings.now()["lit_color"], "")
            for bad in ({"lit_color": "nope"}, {"lit_strength": 0}):
                with self.assertRaises(ValueError):
                    settings.update(bad)

    def test_flashing_mutes_flash(self):
        levels = set()
        for now in (0, 0.5):
            frame = service.finish(make("flicker").frame(1), "join", {"Cough": ((0, 0, 1), True)},
                                   (1, 0.3, 0), 100, now)
            levels.add(frame["buttons"]["Cough"])
        self.assertEqual(len(levels), 2)


ORIGINAL = r"C:\Program Files\GoXLR Utility\goxlr-daemon.exe"


@unittest.skipUnless(WINDOWS, "test_linux.py has the same for Linux")
class StartupTests(Folder):
    def target(self, link):
        return subprocess.run(["powershell", "-NoProfile", "-Command",
                               "(New-Object -ComObject WScript.Shell).CreateShortcut($env:L).TargetPath"],
                              env={**os.environ, "L": str(link)}, capture_output=True, text=True).stdout.strip()

    def test_only_removes_the_original_when_allowed(self):
        link = self.folder / startup.UTILITY
        startup.make_link(link, ORIGINAL, "", self.folder)
        startup.make_link(self.folder / "Other.lnk", sys.executable, "", self.folder)
        before = link.read_bytes()
        self.assertFalse(startup.turn_on(self.folder))
        self.assertEqual(link.read_bytes(), before)
        self.assertFalse(startup.is_on(self.folder))

        self.assertTrue(startup.turn_on(self.folder, replace=True))
        self.assertEqual(self.target(link).lower(), str(startup.CUSTOM).lower())
        self.assertEqual(Path(self.target(self.folder / startup.OURS)).name, "pythonw.exe")
        self.assertEqual(startup.originals(self.folder), [])
        self.assertTrue(startup.turn_on(self.folder))  # ours isn't in the way

        startup.turn_off(self.folder)
        startup.turn_off(self.folder)
        self.assertEqual([p.name for p in self.folder.glob("*.lnk")], ["Other.lnk"])

    def test_turning_off_leaves_the_original_alone(self):
        link = self.folder / startup.UTILITY
        startup.turn_on(self.folder)
        startup.make_link(link, ORIGINAL, "", self.folder)  # it put itself back
        self.assertEqual(startup.originals(self.folder), [link])
        startup.turn_off(self.folder)
        self.assertTrue(link.exists())
        self.assertFalse(startup.is_on(self.folder))


class WholeProgramTests(Folder):
    def test_commands_start_and_stop_a_real_service(self):
        fake = FakeUtility()
        self.addCleanup(fake.stop)
        env = {**os.environ, "GOXLRGB_DATA": str(self.folder), "GOXLRGB_PORT": str(fake.server_port),
               "GOXLRGB_PIPE": pipe_name("test-whole")}

        command = [str(ROOT / "rgb.cmd")] if WINDOWS else [sys.executable, "-m", "goxlrgb"]
        if not WINDOWS:
            env |= {"PYTHONPATH": str(ROOT), "GOXLRGB_PAGE_PORT": "0"}

        def rgb(*arguments):
            done = subprocess.run([*command, *arguments], env=env, cwd=self.folder,
                                  capture_output=True, text=True, timeout=30)
            return done.returncode, done.stdout + done.stderr

        self.assertIn("isn't running", rgb("status")[1])
        try:
            code, text = rgb("play", "fire", "--color", "blue")
            self.assertEqual(code, 0, text)
            self.assertIn("Playing", text)
            self.assertEqual(rgb("set", "--color", "nope")[0], 1)
            self.assertIn("already running", rgb("service")[1])
            time.sleep(5.5)
            text = rgb("status")[1]
            self.assertAlmostEqual(float(text.split("mutes join, ")[1].split()[0]), 15, delta=1, msg=text)  # the default
            self.assertIn("Stopped", rgb("stop")[1])
            self.assertIsNone(fake.frames[-1][1])
            self.assertIn("Playing", rgb("play")[1])
            count = len(fake.frames)
            self.assertIn("Restarted", rgb("restart")[1])
            wait_for(lambda: len(fake.frames) > count + 30)  # it carries on by itself
        finally:
            rgb("quit")
        wait_for(lambda: "isn't running" in rgb("status")[1], 8)
        self.assertIsNone(fake.frames[-1][1])


if __name__ == "__main__":
    unittest.main()
