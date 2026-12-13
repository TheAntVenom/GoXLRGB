"""Effects made of layers, which is what the effects creator makes.

A design is plain data: {"name": ..., "layers": [...]}, with the top layer first. Each layer has the lights it uses,
a look, its colors, and how it joins the layers below. clean() checks one, and Layers plays it.
"""
import base64
import binascii
import colorsys
import json
import math
import random
import zlib

from .effects import (BUTTONS, DIALS, FADERS, LIGHTS, LOGO, PLACES, SCREENS, Noise, Snake, build, heat, hexed, lit,
                      parse_color)


def light_id(name):
    """Fader lights are ("A", 3) in effects, and A3 in designs."""
    return name if isinstance(name, str) else f"{name[0]}{name[1]}"


NAMES = {light_id(name): name for name in PLACES}  # every light a design can use
GROUPS = {
    "Faders": [light_id((f, i)) for f in FADERS for i in range(LIGHTS)],
    "Mutes": [*(f"Fader{i}Mute" for i in range(1, 5)), "Bleep", "Cough"],
    "Screens": list(SCREENS),
    "Knobs": list(DIALS),
    "Effects": [b for b in BUTTONS if b.startswith("Effect")],
    "Sampler": [b for b in BUTTONS if b.startswith("Sampler")],
    "Logo": list(LOGO),
}
# What each look is called, which settings it uses, and what its colors mean.
LOOKS = {
    "solid": ("Solid", ("direction",), "One color, or several blended across the lights."),
    "breathe": ("Breathe", ("speed",), "Fades through these colors and back."),
    "wave": ("Wave", ("speed", "size", "direction"), "These colors roll across the lights."),
    "fire": ("Fire", ("speed", "size"), "From coolest to hottest."),
    "flicker": ("Flicker", ("speed", "size"), "From darkest to brightest."),
    "sparkle": ("Sparkle", ("speed", "size"), "The first is the background. Sparks flash to the last."),
    "chase": ("Chase", ("speed", "size"), "From the background to the head of the chase."),
}
MIXES = {"cover": "Cover them", "add": "Add light", "dim": "Dim them"}
MOST_LAYERS, MOST_COLORS, LONGEST_NAME = 12, 8, 40
PREFIX = "GoXLRGB1:"  # shared text starts with this; the 1 is the format's version


# ---------------------------------------------------------------- checking designs

def number(layer, key, default, low, high):
    value = layer.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ValueError(f"A layer's {key} must be from {low:g} to {high:g}.")
    return value


def choice(layer, key, default, options):
    value = layer.get(key, default)
    if not isinstance(value, str) or value not in options:
        raise ValueError(f"A layer's {key} must be one of: {', '.join(options)}.")
    return value


def clean_layer(layer):
    if not isinstance(layer, dict):
        raise ValueError("That isn't a layer.")
    lights, colors = layer.get("lights", []), layer.get("colors")
    if not isinstance(lights, list) or not all(isinstance(light, str) and light in NAMES for light in lights):
        raise ValueError("A layer uses a light that doesn't exist.")
    if (not isinstance(colors, list) or not 1 <= len(colors) <= MOST_COLORS
            or not all(isinstance(color, str) for color in colors)):
        raise ValueError(f"A layer needs 1 to {MOST_COLORS} colors.")
    used = set(lights)
    return {"look": choice(layer, "look", "solid", LOOKS),
            "lights": [light for light in NAMES if light in used],
            "colors": [hexed(parse_color(color)) for color in colors],
            "speed": number(layer, "speed", 1, 0.1, 5),
            "size": number(layer, "size", 50, 0, 100),
            "strength": number(layer, "strength", 100, 0, 100),
            "direction": number(layer, "direction", 0, 0, 359),
            "mix": choice(layer, "mix", "cover", MIXES),
            "hidden": layer.get("hidden") is True}


def clean(design, named=True):
    """A checked copy of a design, with nothing unknown in it. Raises ValueError if it isn't valid."""
    if not isinstance(design, dict) or not isinstance(design.get("layers"), list):
        raise ValueError("That isn't an effect.")
    name = design.get("name", "")
    if not isinstance(name, str):
        raise ValueError("That isn't a name.")
    name = " ".join("".join(c if c.isprintable() else " " for c in name).split())[:LONGEST_NAME].strip()
    if named and not name:
        raise ValueError("Give your effect a name first.")
    if len(design["layers"]) > MOST_LAYERS:
        raise ValueError(f"An effect can have up to {MOST_LAYERS} layers.")
    return {"name": name, "layers": [clean_layer(layer) for layer in design["layers"]]}


def to_text(design):
    """A design as text to share."""
    data = json.dumps(clean(design, named=False), separators=(",", ":")).encode()
    return PREFIX + base64.urlsafe_b64encode(zlib.compress(data, 9)).decode()


def from_text(text):
    """The design in shared text. It's only ever treated as data, and checked before it's used."""
    text = "".join(text.split()) if isinstance(text, str) else ""
    if not text.startswith(PREFIX):
        raise ValueError("That isn't a copied GoXLRGB effect.")
    try:
        unpacker = zlib.decompressobj()
        data = unpacker.decompress(base64.b64decode(text[len(PREFIX):], b"-_", validate=True), 1 << 16)
        if unpacker.unconsumed_tail or not unpacker.eof:
            raise ValueError
        design = json.loads(data)
    except (ValueError, RecursionError, zlib.error, binascii.Error):
        raise ValueError("That copied effect is damaged or incomplete.") from None
    return clean(design, named=False)


# ---------------------------------------------------------------- playing them

def ramp(colors, at):
    """A color along a row of evenly spaced ones, with at from 0 to 1."""
    if len(colors) == 1:
        return colors[0]
    at = min(max(at, 0), 1) * (len(colors) - 1)
    i = min(int(at), len(colors) - 2)
    part = at - i
    return tuple(a + (b - a) * part for a, b in zip(colors[i], colors[i + 1]))


def track():
    """How far along the snake's path each light is, and the path's length."""
    at, snake = {}, Snake()
    for name, along in snake.at:
        at.setdefault(name, along)
    return at, snake.total


TRACK, TRACK_LENGTH = track()
NOISE = Noise(random.Random(7))


class Layer:
    """One layer, ready to play. Everything depends only on its own clock, so it's smooth at any rate."""

    def __init__(self, layer, key):
        self.layer, self.key = layer, key
        self.lights = [NAMES[light] for light in layer["lights"]]
        self.colors = [parse_color(color) for color in layer["colors"]]
        if len(self.colors) == 1 and layer["look"] != "solid":
            self.colors = [tuple(0.05 * c for c in self.colors[0]), *self.colors]
        self.scale = 2 ** ((layer["size"] - 50) / 25)  # a quarter to four times
        angle = math.radians(layer["direction"])
        along = {name: PLACES[name][0] * math.cos(angle) + PLACES[name][1] * math.sin(angle) for name in self.lights}
        low = min(along.values(), default=0)
        self.along = {name: value - low for name, value in along.items()}
        self.length = max(self.along.values(), default=0) or 1
        self.spots = {name: random.Random(f"{key} {light_id(name)}").random() for name in self.lights}
        self.level = getattr(self, layer["look"])
        if layer["look"] == "chase":
            self.lay_track()

    def lay_track(self):
        """Run through this layer's lights only, without waiting at the gaps between them."""
        self.track, total, before = {}, 0, None
        for name in sorted(self.lights, key=TRACK.get):
            if before is not None:
                total += min(TRACK[name] - TRACK[before], 1.5)
            self.track[name], before = total, name
        self.track_length = total + 1.5

    def solid(self, name, t):
        return self.along[name] / self.length

    def breathe(self, name, t):
        return 0.5 - 0.5 * math.cos(t * math.pi / 2)

    def wave(self, name, t):
        # Around the colors and back to the first one.
        return (self.along[name] / (10 * self.scale) - t / 4) % 1

    def fire(self, name, t):
        return heat(NOISE, name, t / 2, 200 * self.key, self.scale)

    def flicker(self, name, t):
        x, y = (v / self.scale for v in PLACES[name])
        z = 31 * self.key
        big = NOISE(x / 2.6 - t * 0.5, y / 2.6 - t * 0.2, t * 1.3 + z)
        small = NOISE(x / 1.1 + t * 0.6 + 50, y / 1.1 - t * 0.8, t * 3.2 + z)
        return (0.62 * big + 0.38 * small - 0.5) * 2 + 0.5

    def sparkle(self, name, t):
        """Each light takes turns of about a second, and sparks in some of them."""
        spot = self.spots[name]
        turn, part = divmod(t * (0.8 + 0.5 * spot) + spot * 40, 1)
        lucky = NOISE.table[int(turn * 7919 + spot * 4096) & 4095]
        if lucky > 0.05 + 0.6 * self.layer["size"] / 100:
            return 0
        return min(part / 0.12, 1) * (1 - part) ** 1.5

    def chase(self, name, t):
        behind = (13 * t - self.track[name]) % self.track_length
        tail = min(5 * self.scale, self.track_length)
        return (1 - behind / tail) ** 1.5 if behind < tail else 0

    def draw(self, below, t):
        strength, mix = self.layer["strength"] / 100, self.layer["mix"]
        colors = self.colors + self.colors[:1] if self.layer["look"] == "wave" else self.colors
        for name in self.lights:
            color, under = ramp(colors, self.level(name, t)), below[name]
            if mix == "cover":
                below[name] = tuple(u + (c - u) * strength for c, u in zip(color, under))
            elif mix == "add":
                below[name] = tuple(min(u + c * strength, 1) for c, u in zip(color, under))
            else:
                light = 1 - strength * (1 - max(color))
                below[name] = tuple(u * light for u in under)


class Layers:
    """Plays a design. It can be changed while it plays, and the layers that stay carry on smoothly."""
    speed = 1

    def __init__(self, design, keys=None):
        self.clocks, self.seconds = {}, 0
        self.change(design, keys)

    def change(self, design, keys=None):
        """keys says which layer is which, for when they move. Normally they're just counted."""
        layers = design["layers"]
        if not isinstance(keys, list) or len(keys) != len(layers) or not all(type(key) is int for key in keys):
            keys = range(len(layers))
        self.clocks = {key: self.clocks.get(key, 0) for key in keys}
        self.layers = [Layer(layer, key) for layer, key in zip(layers, keys) if not layer["hidden"]][::-1]

    def frame(self, seconds):
        passed, self.seconds = seconds - self.seconds, seconds
        layers, clocks, lights = self.layers, self.clocks, dict.fromkeys(PLACES, (0, 0, 0))
        for layer in layers:
            clock = clocks[layer.key] = clocks.get(layer.key, 0) + passed * layer.layer["speed"]
            layer.draw(lights, clock)
        return build(lambda name: lit(lights[name]))

    def sample(self):
        """Eight colors that give an idea of it."""
        frame = Layers({"layers": [layer.layer for layer in self.layers[::-1]]}).frame(2)
        buttons = frame["buttons"]
        return [frame["faders"]["A"][2], frame["faders"]["C"][7], buttons["Fader2Mute"], buttons["EffectSelect3"],
                frame["encoders"]["Reverb"][1], buttons["EffectRobot"], buttons["SamplerTopLeft"],
                frame["simple"]["Scribble3"]]


# ---------------------------------------------------------------- where to start from

def starter(*layers):
    """Short layers: (look, groups, colors) and any other settings."""
    every = [light for lights in GROUPS.values() for light in lights]
    return clean({"layers": [
        {"look": look, "lights": [light for g in groups for light in GROUPS[g]] if groups else every,
         "colors": colors.split(), **more} for look, groups, colors, more in layers]}, named=False)


STARTERS = {
    "One color": starter(("solid", (), "FF4500", {})),
    "Fire": starter(("fire", (), "000000 8C0000 FF2200 FF7800 FFD21E", {})),
    "Flicker": starter(("flicker", (), "1F0800 FF4500", {})),
    "Rainbow wave": starter(("wave", (), "FF0000 FFC800 00FF14 00E6FF 1E1EFF FF00D2", {"size": 60})),
    "Ice storm": starter(
        ("sparkle", ("Sampler",), "000000 FFFFFF", {"mix": "add", "speed": 1.4}),
        ("solid", ("Knobs",), "E6F2FF", {}),
        ("breathe", ("Mutes",), "400717 FF1F8C", {}),
        ("fire", ("Faders",), "000818 0038C8 1FB4FF DCF8FF", {}),
        ("wave", (), "008C99 381AFF 9900FF 381AFF", {"speed": 0.6, "size": 70, "direction": 30})),
}


# ---------------------------------------------------------------- surprises

# How far apart the hues are, from 0 to 1 around the color wheel.
HARMONIES = ((0, 0.08, 0.16), (0, 0.5, 0.06), (0, 0.33, 0.67), (0, 0.42, 0.58), (0, 0.12, 0.5), (0, 0, 0.5))
HUES = ("Crimson", "Ember", "Golden", "Lime", "Emerald", "Mint", "Arctic", "Azure", "Cobalt", "Violet", "Magenta", "Rose")
THINGS = ("Drift", "Storm", "Pulse", "Tide", "Static", "Bloom", "Echo", "Mirage", "Circuit", "Aurora", "Haze", "Comet",
          "Reactor", "Lagoon", "Signal", "Nebula")


def surprise(rng=random):
    """A random effect, with colors that go together and something happening on the faders."""
    start = rng.random()
    hues = [start + apart for apart in rng.choice(HARMONIES)]

    def color(hue, value=1.0, strength=None):
        strength = rng.uniform(0.85, 1) if strength is None else strength
        return hexed(colorsys.hsv_to_rgb(hue % 1, strength, value))

    def glow(hue, other):
        """From nearly dark, through a hue, to a bright touch of another."""
        return [color(hue, 0.08), color(hue, 0.6), color(hue), color(other, 1, rng.uniform(0.35, 0.8))]

    def layer(look, groups, colors, mix="cover", **more):
        return {"look": look, "lights": [light for group in groups for light in GROUPS[group]], "colors": colors,
                "mix": mix, "speed": round(rng.uniform(0.5, 1.5), 1), "size": rng.randrange(30, 81, 5),
                "direction": rng.randrange(0, 360, 45), **more}

    first, second, third = hues
    layers = []
    base = rng.choice(("wave", "wave", "flicker", "breathe", "solid"))
    layers.append(layer(base, GROUPS, {
        "wave": [color(first), color(second), color(third)] if rng.random() < 0.7 else [color(first), color(second, 0.15)],
        "flicker": glow(first, second)[:3], "breathe": [color(first, 0.2), color(second)],
        "solid": [color(first, 0.7), color(second, 0.7)]}[base]))
    look = rng.choice(("fire", "fire", "flicker", "chase", "wave"))
    layers.append(layer(look, ["Faders"], [color(first), color(second), color(second, 0.1)] if look == "wave" else
                        glow(rng.choice(hues), second)))
    if rng.random() < 0.7:
        layers.append(layer(rng.choice(("solid", "breathe")), ["Mutes"], [color(second, 0.3), color(second)]))
    if rng.random() < 0.6:
        layers.append(layer("solid", rng.choice((["Knobs"], ["Knobs", "Logo"], ["Screens"])), [color(third, 1, rng.choice((0.1, 0.9)))]))
    if rng.random() < 0.5:
        layers.append(layer("sparkle", rng.choice((["Sampler"], ["Sampler", "Effects"], list(GROUPS))),
                            ["000000", color(third, 1, rng.uniform(0, 0.4))], "add", size=rng.randrange(15, 60, 5)))
    name = f"{HUES[round(start * len(HUES)) % len(HUES)]} {rng.choice(THINGS)}"
    return clean({"name": name, "layers": layers[::-1]})
