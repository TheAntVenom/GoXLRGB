"""Checks effects made of layers, and saving and sharing them. Never contacts the GoXLR."""
import base64
import json
import random
import unittest
import zlib

from goxlrgb import layers as l
from goxlrgb.effects import DIMMEST, PLACES, lit
from goxlrgb.library import Library
from goxlrgb.settings import Settings
from test_goxlrgb import Folder, ServiceTests as Base, wait_for

RED = {"look": "solid", "lights": ["A0", "Cough"], "colors": ["FF0000"]}


def design(*layers, name="Mine"):
    return {"name": name, "layers": [{**RED, **layer} for layer in layers]}


def play(*layers, at=1.0, keys=None):
    return l.Layers(l.clean(design(*layers)), keys).frame(at)


class LayerTests(unittest.TestCase):
    def test_groups_cover_every_light_once(self):
        lights = [light for group in l.GROUPS.values() for light in group]
        self.assertEqual(sorted(lights), sorted(l.NAMES))
        self.assertEqual(len(lights), len(PLACES))

    def test_layers_cover_add_and_dim(self):
        blue = {"lights": ["Cough"], "colors": ["0000FF"]}
        self.assertEqual(play(blue, {})["buttons"]["Cough"], "0000FF")  # the first one is on top
        self.assertEqual(play(blue, {})["faders"]["A"][:2], ["FF0000", "000000"])
        self.assertEqual(play({**blue, "mix": "add"}, {})["buttons"]["Cough"], "FF00FF")
        self.assertEqual(play({**blue, "strength": 0}, {})["buttons"]["Cough"], "FF0000")
        self.assertEqual(play({**blue, "hidden": True}, {})["buttons"]["Cough"], "FF0000")
        self.assertEqual(play({**blue, "mix": "dim", "colors": ["808080"]}, {})["buttons"]["Cough"], "800000")
        self.assertEqual(set(play()["buttons"].values()), {"000000"})

    def test_every_look_moves_smoothly_at_any_place_and_size(self):
        every = list(l.NAMES)
        for look, (_, uses, _) in l.LOOKS.items():
            for size in (0, 50, 100):
                effect = l.Layers(l.clean(design({"look": look, "size": size, "lights": every, "colors": ["000000", "FFFFFF"]})))
                frames = [effect.frame(t / 30) for t in range(90)]
                with self.subTest(look=look, size=size):
                    if "speed" in uses:
                        repeats = sum(a == b for a, b in zip(frames, frames[1:]))
                        self.assertLess(repeats, 10)  # breathing rests a moment at its darkest
                    else:
                        self.assertEqual(frames[0], frames[-1])
            for lights in ([], ["Reverb"]):  # nothing to divide by
                l.Layers(l.clean(design({"look": look, "lights": lights}))).frame(1)

    def test_layers_keep_their_place_when_changed(self):
        breathe = {"look": "breathe", "colors": ["000000", "FFFFFF"]}
        effect = l.Layers(l.clean(design(breathe)), [5])
        effect.frame(1.0)
        before = effect.frame(1.2)["buttons"]["Cough"]
        effect.change(l.clean(design({"lights": ["A1"]}, {**breathe, "speed": 5})), [9, 5])
        self.assertEqual(effect.frame(1.2)["buttons"]["Cough"], before)  # faster from here, without a jump

    def test_dim_colors_keep_their_mix(self):
        for strength in (10, 40, 100):
            breathe = {"look": "breathe", "colors": ["FF4500"], "lights": ["Cough"], "strength": strength}
            effect = l.Layers(l.clean(design(breathe)))
            for t in range(60):
                red, green, blue = (int(effect.frame(t / 15)["buttons"]["Cough"][i:i + 2], 16) for i in (0, 2, 4))
                self.assertGreaterEqual(green, DIMMEST)
                self.assertAlmostEqual(green / red, 69 / 255, delta=0.04)  # still orange
                self.assertEqual(blue, 0)
            red = [int(effect.frame(4 + t / 15)["buttons"]["Cough"][:2], 16) for t in range(31)]  # one way up
            self.assertEqual(red, sorted(red))
            if strength >= 40:  # it keeps moving all the way, apart from where it turns around
                self.assertTrue(all(a < b for a, b in zip(red[2:28], red[3:29])), red)
        self.assertEqual([lit(c) for c in ((0, 0, 0), (1, 0.01, 0), (1, 1, 1), (0.001, 0.0003, 0))], ["000000", "FF0300", "FFFFFF", "000000"])  # bright ones aren't changed
        steps = [int(lit((1, g / 500, 0))[2:4], 16) for g in range(501)]
        self.assertEqual(steps, sorted(steps))

    def test_a_fade_has_the_same_shape_at_any_strength(self):
        for strength in (10, 20, 40, 100):
            effect = l.Layers(l.clean(design({"look": "breathe", "colors": ["FF4500"], "strength": strength})))
            red = [int(effect.frame(4 * t / 120)["buttons"]["Cough"][:2], 16) for t in range(121)]
            seen = [(r / 255) ** (1 / 2.2) for r in red]  # roughly how bright it looks
            low = min(seen) + (max(seen) - min(seen)) / 4
            self.assertAlmostEqual(sum(s <= low for s in seen) / len(seen), 0.3, delta=0.04)

    def test_refuses_what_is_not_an_effect(self):
        for change in ({"lights": ["A15"]}, {"lights": [["A", 1]]}, {"lights": "A1"}, {"colors": []}, {"colors": ["FFF"]},
                       {"colors": ["FFFFFF"] * 9}, {"colors": [5]}, {"look": "explode"}, {"look": []}, {"mix": "x"},
                       {"speed": 0}, {"speed": "1"}, {"speed": float("nan")}, {"size": 101}, {"strength": True}, {"direction": 360}):
            with self.subTest(change), self.assertRaises(ValueError):
                l.clean(design(change))
        for bad in (None, [], {}, {"layers": 5}, {"layers": [5]}, {"name": 5, "layers": []}, design(*[{}] * 13),
                    design({}, name=" \n ")):
            with self.subTest(bad), self.assertRaises(ValueError):
                l.clean(bad)
        tidy = l.clean({**design({"extra": 1}), "name": "  A\nB\x00 " + "x" * 99, "code": "x"})
        self.assertEqual(set(tidy), {"name", "layers"})
        self.assertNotIn("extra", tidy["layers"][0])
        self.assertTrue(tidy["name"].startswith("A B x"))
        self.assertEqual(len(tidy["name"]), 40)

    def test_surprises(self):
        made = [l.surprise(random.Random(seed)) for seed in range(300)]
        self.assertGreater(len({json.dumps(d["layers"]) for d in made}), 295)
        self.assertGreater(len({d["name"] for d in made}), 80)
        for each in made:
            effect = l.Layers(each)
            frames = [effect.frame(t / 4) for t in range(8)]
            self.assertTrue(any(a["faders"] != frames[0]["faders"] for a in frames))  # something always moves
            lights = [c for f in frames for c in (*f["buttons"].values(), *f["faders"]["B"])]
            bright = sum(max(int(c[i:i + 2], 16) for i in (0, 2, 4)) for c in lights) / len(lights)
            self.assertGreater(bright, 50, each)  # and it's never nearly dark

    def test_shared_text(self):
        for name, starter in l.STARTERS.items():
            text = l.to_text({**starter, "name": name})
            self.assertEqual(l.from_text(f"  {text[:50]}\n{text[50:]} "), {**starter, "name": name})
        wrap = lambda data: l.PREFIX + base64.urlsafe_b64encode(zlib.compress(data)).decode()
        for bad in ("", None, 5, "hello", l.PREFIX, l.PREFIX + "!!!", text[:-20], wrap(b"nonsense"), wrap(b"[" * 60000),
                    wrap(b'{"name": "x", "layers": "x"}'), wrap(b" " * 10_000_000)):
            with self.subTest(str(bad)[:20]), self.assertRaises(ValueError):
                l.from_text(bad)


class LibraryTests(Folder):
    def setUp(self):
        super().setUp()
        self.library = Library(self.folder / "effects.json")

    def test_saves_renames_and_deletes(self):
        effect = self.library.save(design({}))
        self.assertEqual(self.library.save(design({}, name="Other name"), effect), effect)
        again = Library(self.library.path)
        self.assertEqual({e: d["name"] for e, d in again.designs.items()}, {effect: "Other name"})
        for taken in ("other NAME", "Fire", "rainbow wave", "mash"):
            with self.assertRaises(ValueError):
                self.library.save(design({}, name=taken))
        self.assertEqual(self.library.free_name("Other name"), "Other name 2")
        self.assertEqual(len(self.library.free_name("x" * 40)), 40)
        second = self.library.save(design({}, name="Other name 2"))
        self.assertEqual(self.library.free_name("Other name 2"), "Other name 3")
        self.library.delete(second)
        self.library.delete(effect)
        for gone in (lambda: self.library.delete(effect), lambda: self.library.save(design({}), effect)):
            with self.assertRaises(ValueError):
                gone()
        self.assertEqual(Library(self.library.path).designs, {})

    def test_keeps_a_copy_of_what_it_cannot_read(self):
        good = l.clean(design({}))
        for text, kept in (("{", 0), ("[]", 0), (json.dumps({"my-1": good, "my-2": {"name": "x"}}), 1)):
            self.library.path.write_text(text)
            self.assertEqual(len(Library(self.library.path).designs), kept)
            self.assertEqual((self.folder / "effects.unreadable.json").read_text(), text)

    def test_settings_find_effects_by_name(self):
        effect = self.library.save(design({}, name="Ice Storm"))
        settings = Settings(self.folder / "settings.json")
        settings.update({"effect": "ice storm", "speed": 2})
        self.assertEqual((settings.values["effect"], settings.title(effect)), (effect, "Ice Storm"))
        settings.update({"effect": "rainbow wave"})
        self.assertEqual(settings.values["effect"], "wave")
        with self.assertRaises(ValueError):
            settings.update({"effect": effect, "color": "red"})
        settings.update({"effect": effect})
        self.assertEqual(Settings(settings.path).now()["effect"], effect)
        settings.library.delete(effect)
        settings.forget(effect)
        self.assertEqual((settings.values["effect"], settings.values["speeds"]), ("flicker", {}))
        self.assertEqual(Settings(settings.path).now()["effect"], "flicker")


class CreatorTests(Base):
    """What the window asks the service while an effect is being made."""

    def ask(self, command, connection="window", **details):
        return self.service.answer({"command": command, **details}, connection)

    def test_preview_shows_without_changing_the_settings(self):
        self.ask("preview", design=design({}, name=""), keys=[3])  # it doesn't need a name yet
        self.state("playing")
        wait_for(lambda: self.fake.frames and self.button("Cough") == "FF0000")
        self.assertFalse(self.settings.now()["playing"])
        self.ask("preview", design=design({"colors": ["00FF00"]}), keys=[3])
        wait_for(lambda: self.button("Cough") == "00FF00")
        with self.assertRaises(ValueError):
            self.ask("preview", design=design({"look": "x"}))
        self.ask("preview", "another window", design=None)  # it isn't theirs to stop
        self.assertIsNotNone(self.service.preview)
        self.ask("preview", design=None)
        self.state("stopped")
        self.assertIsNone(self.fake.frames[-1][1])

    def test_pausing_holds_still(self):
        moving = design({"look": "breathe", "colors": ["000000", "FFFFFF"], "speed": 5})
        self.ask("preview", design=moving, paused=True)
        wait_for(lambda: len(self.fake.frames) > 4)
        self.assertEqual(self.fake.frames[-1][1], self.fake.frames[-3][1])
        self.ask("preview", design=moving, paused=False)
        wait_for(lambda: self.fake.frames[-1][1] != self.fake.frames[-2][1])

    def test_preview_works_without_a_goxlr(self):
        self.fake.mixers = {}
        self.ask("preview", design=design({}))
        self.state("No full-size GoXLR")
        frame = self.service.answer({"command": "status", "frame": True})["frame"]
        self.assertEqual(frame["buttons"]["Cough"], "FF0000")

    def test_saving_plays_it_and_deleting_moves_on(self):
        effect = self.ask("save", design=design({}))["effect"]
        wait_for(lambda: self.fake.frames and self.button("Cough") == "FF0000")
        self.assertEqual(self.service.answer({"command": "status"})["title"], "Mine")
        listed = self.service.answer({"command": "look"})["effects"][-1]
        self.assertEqual((listed["name"], listed["title"], listed["own"]), (effect, "Mine", True))
        self.assertEqual(self.ask("design", effect=effect)["design"], l.clean(design({})))
        self.ask("save", design=design({"colors": ["00FF00"]}), effect=effect)
        wait_for(lambda: self.button("Cough") == "00FF00")
        text = self.ask("copy", design=design({}))["text"]
        self.assertEqual(self.ask("paste", text=text)["design"]["name"], "Mine 2")
        self.ask("delete", effect=effect)
        self.assertEqual(self.settings.now()["effect"], "flicker")
        self.state("playing")

    def test_everything_the_window_needs_is_json(self):
        creator = json.loads(json.dumps(self.ask("creator")))
        self.assertEqual([look["name"] for look in creator["looks"]], list(l.LOOKS))
        for starter in creator["starters"]:
            self.assertEqual(l.clean(starter["design"], named=False), starter["design"])


for name in dir(Base):  # only the tests above, not the ones from the class this builds on
    if name.startswith("test_") and name not in vars(CreatorTests):
        setattr(CreatorTests, name, None)
del Base


if __name__ == "__main__":
    unittest.main()
