"""Every light on the GoXLR, and the effects that draw on them.

An effect has frame(seconds), which returns one frame for the utility's SetLiveLighting request.
Seconds never go backwards.
"""
import colorsys
import math
import random

FADERS = "ABCD"
LIGHTS = 15
# Where each light is, from a photo of the device: (across, up), both 0 to 10.
FADER_ACROSS = (0.6, 1.7, 2.8, 3.9)
FADER_UP = [2.4 + 5.4 * i / (LIGHTS - 1) for i in range(LIGHTS)]
SCREENS = {f"Scribble{i + 1}": (x, 9.0) for i, x in enumerate(FADER_ACROSS)}
LOGO = {"Accent": (7.2, 9.8)}  # also lights the side vents
DIALS = {"Reverb": (6.6, 8.6), "Pitch": (8.0, 8.6), "Echo": (6.6, 6.7), "Gender": (8.0, 6.7)}
BUTTONS = {
    **{f"Fader{i + 1}Mute": (x, 1.0) for i, x in enumerate(FADER_ACROSS)},
    **{f"EffectSelect{i + 1}": (5.2, 9.2 - 0.7 * i) for i in range(6)},
    "EffectMegaphone": (9.5, 9.2), "EffectRobot": (9.5, 8.3), "EffectHardTune": (9.5, 7.4),
    "EffectFx": (9.5, 6.4),
    "SamplerSelectA": (5.2, 4.2), "SamplerSelectB": (5.2, 3.0), "SamplerSelectC": (5.2, 1.8),
    "SamplerTopLeft": (6.5, 3.9), "SamplerTopRight": (8.0, 3.9), "SamplerClear": (7.25, 2.75),
    "SamplerBottomLeft": (6.5, 1.6), "SamplerBottomRight": (8.0, 1.6),
    "Bleep": (9.5, 4.5), "Cough": (9.5, 2.5),
}
# Every light by name. Fader lights are named (fader, light), counted from the bottom.
PLACES = {**SCREENS, **LOGO, **DIALS, **BUTTONS,
          **{(f, i): (x, up) for f, x in zip(FADERS, FADER_ACROSS)
             for i, up in enumerate(FADER_UP)}}


def build(color_of, cover=False):
    """Make a frame by asking color_of(name) for each light. cover hides muted/active buttons too."""
    return {
        "faders": {f: [color_of((f, i)) for i in range(LIGHTS)] for f in FADERS},
        "buttons": {b: color_of(b) for b in BUTTONS},
        "encoders": {d: dial(color_of(d)) for d in DIALS},
        "simple": {s: color_of(s) for s in (*SCREENS, *LOGO)},
        "cover_lit_buttons": cover,
    }


def hexed(rgb):
    return "".join(f"{round(255 * min(max(c, 0), 1)):02X}" for c in rgb)


# Below this, out of 255, a light's red, green or blue part may not show. `dim_test.py` helps to check it.
DIMMEST = 4


def lit(rgb):
    """The color to send for a light. Very dim ones need all their parts to show, as orange would otherwise turn
    red when its little bit of green went out. So each color has a lowest brightness, and the dim end of its range,
    up to 4 times that, is squeezed to fit above it. Nothing gets stuck at the bottom of a fade. Black stays black."""
    rgb = tuple(min(max(c, 0), 1) for c in rgb)
    top = max(rgb)
    if top * 255 < 0.5:
        return "000000"
    lowest = 0
    for part in rgb:
        share = part / top
        # Parts too small to change the color don't count. In between, they count for some of it.
        counts = min(max((share - 0.05) / 0.2, 0), 1)
        if counts:
            lowest = max(lowest, DIMMEST / 255 * counts / share)
    if top >= 4 * lowest:
        return hexed(rgb)
    scale = (lowest + 0.75 * top) / top
    return hexed(c * scale for c in rgb)


COLORS = {"orange": (1, 0.27, 0), "red": (1, 0, 0), "green": (0, 1, 0.08), "blue": (0, 0.12, 1),
          "purple": (0.55, 0, 1), "silver": (0.72, 0.78, 0.85)}


def parse_color(text):
    """A name from COLORS, or RRGGBB with or without a #."""
    if text.lower() in COLORS:
        return COLORS[text.lower()]
    digits = text.removeprefix("#")
    if len(digits) != 6 or any(c not in "0123456789abcdefABCDEF" for c in digits):
        raise ValueError(f"{text!r} isn't a color. Use {', '.join(COLORS)}, or a code like FF8800.")
    return tuple(int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4))


def dial(color):
    """Unlit part of the ring, lit part, then the knob itself. The unlit part is a dim version, so the
    dial's setting can still be read."""
    dim = lit(int(color[i:i + 2], 16) / 255 / 6 for i in (0, 2, 4))
    return [dim, color, color]


def flame(heat, color=None):
    """Black, red, orange, then yellow. With a color: black, that color, then a brighter tint."""
    if color is None:
        return lit((heat * 2.2, heat * 1.5 - 0.55, heat * 1.2 - 1.05))
    # Red and orange get hotter through yellow, as adding white would turn them pink.
    warm = max(0, color[0] - max(color[1:]))
    tint = (1, 1 - 0.35 * warm, 1 - warm)
    return lit(c * min(heat * 1.7, 1) + t * max(heat * 1.1 - 0.65, 0) for c, t in zip(color, tint))


class Noise:
    """Smooth random hills, from 0 to 1, in three directions."""

    def __init__(self, rng):
        self.table = [rng.random() for _ in range(4096)]

    def __call__(self, x, y, z):
        cells = [math.floor(v) for v in (x, y, z)]
        fx, fy, fz = (t * t * (3 - 2 * t) for t in (x - cells[0], y - cells[1], z - cells[2]))
        total = 0
        for i, wx in ((0, 1 - fx), (1, fx)):
            for j, wy in ((0, 1 - fy), (1, fy)):
                for k, wz in ((0, 1 - fz), (1, fz)):
                    spot = ((cells[0] + i) * 73856093 ^ (cells[1] + j) * 19349663
                            ^ (cells[2] + k) * 83492791)
                    total += wx * wy * wz * self.table[(spot ^ spot >> 12) & 4095]
        return total


def flames(noise, column, light, t, size=1):
    """How hot a light is, with flames gliding up its column. Light is counted from the bottom, up to 14."""
    # Flames rising through it, with gaps between them. Smaller ones rise faster.
    big = noise((light - 24 * t) / (4 * size), column + 3, t * 2.5)
    small = noise((light - 36 * t) / (2.2 * size), column + 6, t * 4)
    fire = min(max((0.65 * big + 0.35 * small - 0.5) * 2.6 + 0.55, 0), 1)
    # How high they reach keeps changing, and the bottom always glows a little.
    reach = (6 + 14 * noise(t * 4, column, 0.5)) * size ** 0.5
    return min(max((1 - light / reach) * (0.18 + 0.95 * fire), 0), 1)


def heat(noise, name, t, column=0, size=1):
    """How hot any light is. Another column gives another fire."""
    if isinstance(name, tuple):
        return flames(noise, column + 10 * FADERS.index(name[0]) + 0.5, name[1], t, size)
    across, up = PLACES[name]
    # Single lights never go fully dark.
    return max(flames(noise, column + 10 * round(across) + 50.5, up / 10 * (LIGHTS - 1), t, size), 0.2)


class Fire:
    """Each fader has its own column of flames. The other lights share columns across the device.

    Every light is worked out for the exact moment of each frame. Flames that move in steps look stuttery, and
    worse when the steps and the updates are almost in time with each other.
    """
    speed = 0.5

    def __init__(self, color=None, seed=None):
        self.tint = color and parse_color(color)
        self.noise = Noise(random.Random(seed))

    def frame(self, seconds):
        return build(lambda name: flame(heat(self.noise, name, seconds), self.tint))


class Wave:
    speed = 0.5

    def frame(self, seconds):
        def color(name):
            across, up = PLACES[name]
            return lit(colorsys.hsv_to_rgb((across / 10 + up / 28 - seconds / 4) % 1, 1, 0.85))
        return build(color)


class Mash:
    """Every light jumps between loud random colors, each on its own beat."""
    speed = 1

    def __init__(self, seed=None):
        self.random = random.Random(seed)
        self.now = {name: (0, "000000") for name in PLACES}

    def frame(self, seconds):
        for name, (until, _) in self.now.items():
            if seconds >= until:
                color = lit(colorsys.hsv_to_rgb(self.random.random(), 1, 1))
                self.now[name] = (seconds + self.random.uniform(0.08, 0.3), color)
        return build(lambda name: self.now[name][1], cover=True)


def strip(fader, down=False):
    lights = [(fader, i) for i in range(LIGHTS)]
    return lights[::-1] if down else lights


class Snake:
    """A white snake crawling a loop that visits every light. It's on green unless told otherwise."""
    speed = 1
    PATH = [
        *strip("A"), "Scribble1", "Scribble2", *strip("B", down=True), "Fader2Mute", "Fader3Mute",
        *strip("C"), "Scribble3", "Scribble4", *strip("D", down=True), "Fader4Mute",
        "SamplerSelectC", "SamplerSelectB", "SamplerSelectA",
        *(f"EffectSelect{i}" for i in range(6, 0, -1)),
        "Reverb", "Echo", "Gender", "Pitch", "Accent", "EffectMegaphone", "EffectRobot",
        "EffectHardTune", "EffectFx", "Bleep", "Cough", "SamplerBottomRight", "SamplerTopRight",
        "SamplerClear", "SamplerTopLeft", "SamplerBottomLeft", "SamplerSelectC",
        "Fader4Mute", "Fader3Mute", "Fader2Mute", "Fader1Mute",
    ]
    LENGTH = 7  # in the same units as PLACES
    PACE = 13  # per second, always steady: pauses look like lag
    GREEN, WHITE = (0, 0.35, 0.02), (1, 1, 1)

    def __init__(self, color=None):
        self.ground = tuple(0.35 * c for c in parse_color(color)) if color else self.GREEN
        self.at, self.total = [], 0
        for name, following in zip(self.PATH, self.PATH[1:] + self.PATH[:1]):
            self.at.append((name, self.total))
            self.total += math.dist(PLACES[name], PLACES[following])

    def frame(self, seconds):
        head = self.PACE * seconds
        white = dict.fromkeys(PLACES, 0)
        for name, at in self.at:
            behind = (head - at) % self.total
            if behind < self.LENGTH:
                white[name] = max(white[name], 1 - (behind / self.LENGTH) ** 2)
        return build(lambda name: lit(g + (w - g) * white[name]
                                        for g, w in zip(self.ground, self.WHITE)), cover=True)


class Flicker:
    """The whole device glows in one color, lit by a noise map drifting and churning beneath it."""
    speed = 1

    def __init__(self, color=None, seed=None):
        self.color = parse_color(color or "orange")
        self.noise = Noise(random.Random(seed))

    def level(self, name, seconds):
        x, y = PLACES[name]
        # Big patches drifting one way, with smaller, quicker ones crossing them.
        big = self.noise(x / 2.6 - seconds * 0.5, y / 2.6 - seconds * 0.2, seconds * 1.3)
        small = self.noise(x / 1.1 + seconds * 0.6 + 50, y / 1.1 - seconds * 0.8, seconds * 3.2)
        value = min(max((0.62 * big + 0.38 * small - 0.5) * 2 + 0.5, 0), 1)
        return 0.12 + 0.88 * value

    def frame(self, seconds):
        return build(lambda name: lit(c * self.level(name, seconds) for c in self.color))


class Show:
    """3 seconds of fire, 3 of color mashing, then the snake."""
    speed = 1

    def __init__(self):
        self.fire, self.mash, self.snake = Fire(), Mash(), Snake()

    def frame(self, seconds):
        if seconds < 3:
            return self.fire.frame(seconds + 2)  # already burning when it starts
        if seconds < 6:
            return self.mash.frame(seconds - 3)
        return self.snake.frame(seconds - 6)


EFFECTS = {"fire": Fire, "wave": Wave, "mash": Mash, "snake": Snake, "show": Show,
           "flicker": Flicker}
COLORABLE = ("fire", "flicker", "snake")
TITLES = {"flicker": "Flicker", "fire": "Fire", "wave": "Rainbow wave", "snake": "Snake",
          "mash": "Color mash"}


def sample(name, color=None):
    """Eight colors that give an idea of an effect, for showing it in a list."""
    if name == "wave":
        return [hexed(colorsys.hsv_to_rgb(i / 8, 1, 0.9)) for i in range(8)]
    if name == "mash":
        return [hexed(colorsys.hsv_to_rgb(i * 3 % 8 / 8, 1, 1)) for i in range(8)]
    if name == "fire":
        tint = color and parse_color(color)
        return [flame(heat, tint) for heat in (0.25, 0.4, 0.6, 0.95, 0.75, 0.5, 0.35, 0.2)]
    if name == "snake":
        snake = Snake(color)
        return [hexed(g + (w - g) * white for g, w in zip(snake.ground, snake.WHITE))
                for white in (0, 0, 0, 0.3, 0.6, 0.9, 1, 0)]
    return [hexed(c * level for c in parse_color(color or "orange"))
            for level in (0.5, 0.85, 1, 0.6, 0.35, 0.7, 0.95, 0.5)]


def make(name, color=None):
    """Create an effect. Raises ValueError if that isn't possible."""
    if name not in EFFECTS:
        raise ValueError(f"There's no effect called {name!r}. Choose from: {', '.join(EFFECTS)}.")
    if color is None:
        return EFFECTS[name]()
    if name not in COLORABLE:
        raise ValueError(f"{name} uses its own colors. You can color: {', '.join(COLORABLE)}.")
    return EFFECTS[name](color)
