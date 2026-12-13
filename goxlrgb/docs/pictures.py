"""Takes the README's pictures of the app, against a fake utility. Never contacts the real one.

    python docs/pictures.py      (build the app first; needs Pillow)
"""
import os
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "tests")]
from PIL import Image  # noqa: E402
import test_window  # noqa: E402

test_window.PICTURES = HERE


class Pictures(test_window.WindowTests):
    def still(self, name):
        """The window without its borders."""
        self.do("picture", name)
        with Image.open(HERE / f"{name}.png") as shot:
            shot = shot.convert("RGB").crop((8, 30, shot.width - 8, shot.height - 8))
        shot.save(HERE / f"{name}.png", optimize=True)

    def movie(self, name, frames=100):
        """A short loop, with each frame shown for as long as it really took."""
        shots, times = [], []
        for i in range(frames):
            times.append(time.perf_counter())
            self.do("picture", "frame")
            with Image.open(HERE / "frame.png") as shot:
                shots.append(shot.convert("RGB"))
        (HERE / "frame.png").unlink()
        step = round((times[-1] - times[0]) * 1000 / (frames - 1))
        shots = [s.crop((230, 115, 846, 521)) for s in shots]  # only the GoXLR
        wide = Image.new("RGB", (shots[0].width, shots[0].height * 3))
        for i in range(3):
            wide.paste(shots[i * frames // 3], (0, i * shots[0].height))
        colors = wide.quantize(255)
        flat = [s.quantize(palette=colors, dither=Image.Dither.NONE) for s in shots]
        flat[0].save(HERE / f"{name}.gif", save_all=True, append_images=flat[1:], duration=step, loop=0, optimize=False)
        print(name, step, "ms a frame,", (HERE / f"{name}.gif").stat().st_size // 1024, "KB")

    def runTest(self):
        self.reads("State", "Stopped")
        self.do("click", "Fire")
        self.reads("State", "Playing")
        time.sleep(2)
        self.still("app")
        self.movie("fire")
        self.do("click", "NewEffect")
        test_window.wait_for(lambda: self.do("popup") == "True")
        self.do("click", "Ice storm")
        self.reads("LightsTitle", "Which lights")
        self.do("click", "Layer 4: Fire, Faders")
        time.sleep(2)
        self.still("creator")
        (HERE / "popup.png").unlink(missing_ok=True)


if __name__ == "__main__":
    os.chdir(HERE.parent)
    result = unittest.TextTestRunner().run(Pictures())
    sys.exit(not result.wasSuccessful())
