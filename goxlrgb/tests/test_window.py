"""Works GoXLRGB.exe against a fake utility, off screen. Never contacts the real utility or service."""
import json
import os
import subprocess
import time
import unittest
from pathlib import Path

from goxlrgb import ROOT, startup
from test_goxlrgb import ORIGINAL, FakeUtility, Folder, wait_for

PICTURES = ROOT / "build"


class WindowTests(Folder):
    def setUp(self):
        super().setUp()
        self.fake = FakeUtility()
        self.addCleanup(lambda: getattr(self.fake, "stopped", False) or self.fake.stop())
        self.env = {**os.environ, "GOXLRGB_DATA": str(self.folder), "GOXLRGB_PORT": str(self.fake.server_port),
                    "GOXLRGB_PIPE": rf"\\.\pipe\GoXLRGB-test-window-{os.getpid()}",
                    "GOXLRGB_STARTUP": str(self.folder), "GOXLRGB_TEST": "1"}
        if self._testMethodName == "test_notices_the_original_came_back":
            startup.turn_on(self.folder)
            startup.make_link(self.folder / startup.UTILITY, ORIGINAL, "", self.folder)
        self.window = subprocess.Popen([str(ROOT / "GoXLRGB.exe")], env=self.env, cwd=self.folder)
        self.addCleanup(self.window.wait)
        self.addCleanup(self.window.kill)
        self.driver = subprocess.Popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "window" / "drive.ps1"),
             "-Id", str(self.window.pid), "-Pictures", str(PICTURES)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        self.addCleanup(lambda: (self.driver.stdin.close(), self.driver.stdout.close(), self.driver.wait()))
        self.addCleanup(self.rgb, "quit")

    def rgb(self, *arguments):
        return subprocess.run([str(ROOT / "rgb.cmd"), *arguments], env=self.env, capture_output=True, text=True).stdout

    def do(self, verb, name="", value=""):
        self.driver.stdin.write(f"{verb}|{name}|{value}\n")
        self.driver.stdin.flush()
        answer = self.driver.stdout.readline().strip()
        self.assertFalse(answer.startswith("failed") or not answer and verb != "read", (verb, name, answer))
        return answer

    def reads(self, name, text):
        try:
            wait_for(lambda: text in self.do("read", name))
        except AssertionError:
            self.fail(f"{name} says {self.do('read', name)!r}, not {text!r}")

    @property
    def frame(self):
        return self.fake.frames[-1][1]

    def test_everything(self):
        # It starts the service by itself, and plays nothing until asked.
        self.reads("State", "Stopped")
        self.assertEqual(self.fake.frames, [])
        self.do("picture", "stopped")
        self.do("icons")  # fails if the window has none

        self.do("click", "Fire")
        self.reads("State", "Playing")
        self.reads("Play", "Stop")
        self.do("click", "blue")
        wait_for(lambda: int(self.frame["buttons"]["Bleep"][4:], 16) > int(self.frame["buttons"]["Bleep"][:2], 16))
        self.do("slide", "Brightness", "20")
        self.do("slide", "Speed", "0.2")
        wait_for(lambda: "brightness 20%" in self.rgb("status"))
        self.assertIn("speed 0.22", self.rgb("status"))
        self.reads("SpeedText", "0.22")
        self.do("slide", "Brightness", "100")
        self.do("slide", "Updates", "12")
        wait_for(lambda: '"updates": 12' in (self.folder / "settings.json").read_text())
        self.reads("UpdatesText", "12")

        self.do("choose", "MuteNormal")
        wait_for(lambda: self.frame["cover_lit_buttons"] is False)
        self.do("choose", "MuteJoin")
        self.fake.mixers["FAKE"]["levels"]["volumes"]["Chat"] = 60
        self.fake.mute("B", "MutedToX")
        wait_for(lambda: len(set(self.frame["buttons"]["Fader2Mute"][i:i + 2] for i in (0, 2, 4))) == 1)
        self.do("picture", "playing")

        # Changes made elsewhere show up here.
        self.rgb("play", "wave", "--brightness", "50")
        self.reads("BrightnessText", "50%")
        wait_for(lambda: self.do("shows", "Hex") == "False")
        self.do("picture", "wave")

        # The game takes over, then hands back to the effect.
        self.do("click", "PlaySnake")
        self.reads("StageTitle", "Snake")
        self.do("picture", "game")
        self.do("key", "32")  # Space
        self.reads("Hint", "Paused")
        self.do("key", "27")  # Esc
        self.reads("StageTitle", "Live on")
        self.reads("State", "Playing")

        # It asks before removing the original from startup.
        original = self.folder / startup.UTILITY
        startup.make_link(original, ORIGINAL, "", self.folder)
        self.assertEqual(self.do("checked", "Startup"), "Off")
        self.do("toggle", "Startup")
        wait_for(lambda: self.do("popup") == "True", 20)
        self.do("click", "Not now")
        wait_for(lambda: self.do("popup") == "False")
        self.assertEqual((self.do("checked", "Startup"), startup.originals(self.folder)), ("Off", [original]))
        self.do("toggle", "Startup")
        wait_for(lambda: self.do("popup") == "True", 20)
        self.do("click", "Remove from startup")
        wait_for(lambda: startup.is_on(self.folder) and self.do("enabled", "Startup") == "True", 20)
        self.assertEqual((self.do("checked", "Startup"), startup.originals(self.folder)), ("On", []))
        self.do("toggle", "Startup")
        wait_for(lambda: not startup.is_on(self.folder) and self.do("enabled", "Startup") == "True", 20)
        self.assertFalse(original.exists())

        self.fake.custom = False
        self.reads("State", "isn't the custom one")
        self.fake.custom = True
        self.reads("State", "Playing")
        self.fake.stop()
        self.reads("State", "isn't running")
        self.assertEqual(self.do("shows", "FixIt"), "True")
        self.do("picture", "utility-closed")
        self.fake = FakeUtility(self.fake.server_port)
        self.reads("State", "Playing")

        # Closing the window leaves the effect playing.
        self.do("close")
        self.assertEqual(self.window.wait(10), 0)
        count = len(self.fake.frames)
        wait_for(lambda: len(self.fake.frames) > count + 10)

    def test_swaps_an_outdated_service(self):
        self.reads("State", "Stopped")
        self.do("close")
        self.window.wait(10)
        self.rgb("play", "fire")
        code = ROOT / "goxlrgb" / "__init__.py"
        before = code.stat()
        os.utime(code, (before.st_atime, time.time() + 60))  # as if it was just updated
        self.addCleanup(os.utime, code, (before.st_atime, before.st_mtime))
        log = self.folder / "service.log"
        starts = log.read_text().count("started")
        window = subprocess.Popen([str(ROOT / "GoXLRGB.exe")], env=self.env, cwd=self.folder)
        self.addCleanup(window.wait)
        self.addCleanup(window.kill)
        wait_for(lambda: log.read_text().count("started") == starts + 1 and log.read_text().rstrip().endswith("playing"))

    def light(self, name):
        return self.frame["faders"][name[0]][int(name[1:])] if len(name) < 4 else self.frame["buttons"][name]

    def saved(self):
        designs = json.loads((self.folder / "effects.json").read_text())
        return list(designs.values())

    def test_making_an_effect(self):
        self.reads("State", "Stopped")
        self.do("click", "NewEffect")
        wait_for(lambda: self.do("popup") == "True")
        self.do("click", "Ice storm")
        self.reads("State", "Playing on your GoXLR as you edit")
        self.reads("LightsTitle", "Which lights should Sparkle use?")
        self.do("picture", "creator-new")
        self.do("click", "Layer 4: Fire, Faders")
        self.reads("LightsTitle", "Which lights should Fire use?")
        self.assertEqual(self.do("status", "Faders"), "[selected]")
        self.do("picture", "creator")

        # Looks, colors and lights all show on the GoXLR right away.
        self.do("click", "Solid")
        self.do("type", "ColorHex", "#FF0000")
        self.do("click", "Use green")
        wait_for(lambda: self.light("A0") == "00FF14")
        self.do("click", "Faders")
        wait_for(lambda: self.light("A14") != "0038C8" and self.do("status", "Faders") == "[]")
        self.do("click", "Undo")
        wait_for(lambda: self.light("A0") == "00FF14" and self.do("status", "Faders") == "[selected]")
        self.do("slide", "LayerStrength", "0")
        self.reads("LayerStrengthText", "0%")
        wait_for(lambda: self.light("A0") != "00FF14")
        self.do("click", "Undo")
        self.reads("LayerStrengthText", "100%")
        self.do("click", "Redo")
        self.reads("LayerStrengthText", "0%")
        self.do("click", "Undo")

        # It needs a name, which can't be one that's taken.
        self.do("click", "Save")
        self.reads("State", "name first")
        self.do("type", "EffectName", "fire")
        self.do("click", "Save")
        self.reads("State", "already an effect called fire")
        self.do("type", "EffectName", "Green faders")
        self.do("click", "Save")
        self.reads("Save", "Saved")
        self.assertEqual([d["name"] for d in self.saved()], ["Green faders"])
        self.assertEqual(self.saved()[0]["layers"][3]["colors"][0], "00FF14")

        # A layer can be copied, hidden, added and removed, and unsaved changes are asked about.
        self.do("click", "DuplicateLayer")
        self.do("click", "Hide layer 4")
        self.do("click", "Show layer 4")
        self.do("click", "RemoveLayer")
        self.do("click", "AddLayer")
        self.reads("LightsTitle", "Which lights should Solid use?")
        self.reads("CreatorHint", "Choose a group above")
        self.do("click", "Everything")
        wait_for(lambda: self.light("A7") == "FF4500")
        self.do("click", "CopyText")
        self.reads("State", "Copied")
        self.do("click", "Back")
        wait_for(lambda: self.do("popup") == "True")
        self.do("click", "Don't save")
        wait_for(lambda: self.light("A7") == "00FF14")  # the saved one plays
        self.reads("State", "Playing on your GoXLR")
        self.assertEqual(self.do("status", "Green faders"), "[selected]")
        self.do("picture", "own-effect")

        # The copied text comes back as a new effect.
        self.do("click", "NewEffect")
        wait_for(lambda: self.do("popup") == "True")
        self.do("click", "Paste a copied effect")
        wait_for(lambda: self.light("A7") == "FF4500")
        self.reads("LightsTitle", "Which lights")
        self.do("click", "Back")

        self.do("click", "Green faders")
        self.do("click", "EditEffect")
        self.reads("Save", "Saved")
        self.do("click", "DeleteEffect")
        wait_for(lambda: self.do("popup") == "True")
        self.do("click", "Delete")
        wait_for(lambda: not self.saved())
        self.assertEqual(self.do("status", "Flicker"), "[selected]")

    def test_lit_button_options(self):
        self.reads("State", "Stopped")
        self.do("click", "Fire")
        self.reads("State", "Playing")
        self.do("click", "red")  # the fullest the right side gets
        self.fake.mute("B", "MutedToX")
        self.do("click", "LitAdjust")
        wait_for(lambda: '"color": "darken"' in (self.folder / "settings.json").read_text())
        self.reads("LitStrengthText", "50%")
        self.do("slide", "LitStrength", "60")
        wait_for(lambda: '"strength": 60' in (self.folder / "settings.json").read_text())
        self.do("click", "LitBright")
        time.sleep(0.7)
        self.do("picture", "lit")
        self.do("click", "LitColor")
        time.sleep(0.7)
        self.do("picture", "lit-color")

    def test_saving_as_new(self):
        self.reads("State", "Stopped")
        self.do("click", "NewEffect")
        wait_for(lambda: self.do("popup") == "True")
        self.do("click", "One color")
        self.do("type", "EffectName", "Red")
        self.do("click", "Use red")
        self.do("click", "Save")
        self.reads("Save", "Saved")
        self.do("click", "Back")
        time.sleep(1)  # the list is about to get it

        # Open it, change the color, and keep both. The same name gets a number.
        self.do("click", "Red")
        self.do("click", "EditEffect")
        self.reads("Save", "Saved")
        self.do("click", "Use blue")
        self.reads("Save", "Save")
        self.do("click", "SaveNew")
        self.reads("State", "Saved as Red 2")
        self.reads("Save", "Saved")
        self.do("picture", "save-as-new")
        self.assertEqual([(d["name"], d["layers"][0]["colors"]) for d in self.saved()], [("Red", ["FF0000"]), ("Red 2", ["001FFF"])])

        # From there it's the new one that changes, and undoing keeps its name. A name of your own is used as it is.
        self.do("click", "Undo")
        wait_for(lambda: self.light("A7") == "FF0000")
        self.do("click", "Use green")
        self.do("click", "Save")
        wait_for(lambda: [d["layers"][0]["colors"][0] for d in self.saved()] == ["FF0000", "00FF14"])
        self.reads("Save", "Saved")
        self.do("type", "EffectName", "Purple")
        self.do("click", "Use purple")
        self.do("click", "SaveNew")
        wait_for(lambda: [d["name"] for d in self.saved()] == ["Red", "Red 2", "Purple"])
        self.reads("Save", "Saved")
        self.do("click", "Back")
        wait_for(lambda: self.do("status", "Purple") == "[selected]")

    def test_untested_firmware(self):
        self.reads("State", "Stopped")
        self.fake.mixers["FAKE"]["hardware"]["versions"]["firmware"] = [1, 4, 2, 107]
        self.do("click", "Play")
        self.reads("State", "Untested firmware 1.4.2.107")
        wait_for(lambda: self.do("popup") == "True")
        self.do("click", "Not now")
        self.assertFalse(self.fake.frames)
        self.do("click", "FixIt")
        wait_for(lambda: self.do("popup") == "True")
        os.replace(PICTURES / "popup.png", PICTURES / "firmware.png")
        self.do("click", "Try it")
        self.reads("State", "Playing")
        self.reads("Rate", "Untested firmware 1.4.2.107")
        self.do("click", "FixIt")
        wait_for(lambda: self.do("popup") == "True")
        self.do("click", "Open the report page")
        self.reads("State", "Report opened")

    def test_surprise_me(self):
        self.reads("State", "Stopped")
        self.do("click", "NewEffect")
        wait_for(lambda: self.do("popup") == "True")
        self.do("click", "One color")
        wait_for(lambda: self.fake.frames and self.light("A7") == "FF4500")
        place = self.do("where", "Surprise")
        self.do("click", "Surprise")
        wait_for(lambda: self.light("A7") != "FF4500")
        for _ in range(4):  # it stays under the mouse, however many layers there are
            self.do("click", "AddLayer")
        self.assertEqual(self.do("where", "Surprise"), place)
        for _ in range(4):
            self.do("click", "Undo")
        self.do("picture", "surprise")
        self.do("click", "Surprise")
        self.do("click", "Save")  # it comes with a name
        self.reads("Save", "Saved")
        self.assertGreater(len(self.saved()[0]["layers"]), 1)
        self.do("click", "Undo")
        self.do("click", "Undo")
        wait_for(lambda: self.light("A7") == "FF4500")

    def test_painting_lights(self):
        self.reads("State", "Stopped")
        self.do("click", "NewEffect")
        wait_for(lambda: self.do("popup") == "True")
        self.do("click", "One color")
        self.do("click", "Everything")  # off
        wait_for(lambda: self.light("A7") == "000000")
        self.do("press", "43", "262")  # from the bottom of the first fader, in the drawing's own units
        self.do("drag", "43", "60")  # to the top in one go
        self.do("press", "489", "290")
        wait_for(lambda: self.light("A7") == "FF4500")
        self.assertEqual(self.frame["faders"]["A"], ["FF4500"] * 15)
        self.assertEqual(self.light("B7"), "000000")
        self.do("picture", "painted")
        wait_for(lambda: self.light("Cough") == "FF4500")
        self.do("click", "Undo")
        wait_for(lambda: self.light("Cough") == "000000")
        self.assertEqual(self.light("A7"), "FF4500")
        self.do("click", "Undo")  # the whole drag
        wait_for(lambda: self.light("A7") == "000000")

    def test_notices_the_original_came_back(self):
        wait_for(lambda: self.do("popup") == "True", 20)
        self.do("click", "Remove from startup")
        wait_for(lambda: not startup.originals(self.folder), 20)
        self.assertTrue(startup.is_on(self.folder))

    def test_replaces_a_service_that_stopped(self):
        self.reads("State", "Stopped")
        self.rgb("quit")
        self.do("click", "Flicker")
        self.reads("State", "Playing")


if __name__ == "__main__":
    unittest.main()
