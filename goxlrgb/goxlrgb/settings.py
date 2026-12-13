"""What to play and how. Saved in data/settings.json after every change."""
import copy
import json
import os
import re
import threading

from . import DATA
from .effects import EFFECTS, TITLES, hexed, make, parse_color
from .library import Library

PLAYABLE = [name for name in EFFECTS if name != "show"]
MUTES = ("join", "normal", "cover")
LIMITS = {"speed": (0.1, 5), "brightness": (5, 100), "updates": (5, 30), "lit_strength": (5, 100)}
DEFAULTS = {"playing": False, "effect": "flicker", "colors": {}, "speeds": {}, "lit": {}, "brightness": 100,
            "mutes": "join", "updates": 15,  # updates a second
            "firmware": []}  # untested versions the user wants to try
CHANGES = {"playing", "effect", "color", "speed", "brightness", "mutes", "updates", "firmware", "lit_color", "lit_strength"}


def check_number(name, value):
    low, high = LIMITS[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ValueError(f"{name} must be from {low:g} to {high:g}.")
    return value


class Settings:
    def __init__(self, path=None, library=None):
        self.path = path or DATA / "settings.json"
        self.library = library or Library(self.path.with_name("effects.json"))
        self.lock = threading.Lock()
        self.values = copy.deepcopy(DEFAULTS)
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(saved, dict):
            self.restore(saved)

    def find(self, name):
        """The effect with this name, title or id. Raises ValueError if there isn't one."""
        own = self.library.designs
        if name in PLAYABLE or name in own:
            return name
        titles = {title.casefold(): effect for effect, title in TITLES.items()}
        titles |= {design["name"].casefold(): effect for effect, design in own.items()}
        if isinstance(name, str) and name.casefold() in titles:
            return titles[name.casefold()]
        raise ValueError(f"There's no effect called {name!r}. "
                         f"Choose from: {', '.join([*PLAYABLE, *(d['name'] for d in own.values())])}.")

    def title(self, effect):
        design = self.library.designs.get(effect)
        return design["name"] if design else TITLES.get(effect, effect)

    def restore(self, saved):
        """Keep every saved value that's still valid, and the default for the rest."""
        changes = [{"playing": saved.get("playing")}]
        changes += [{name: saved[name]} for name in ("brightness", "mutes", "updates") if name in saved]
        if isinstance(saved.get("firmware"), list):
            changes += [{"firmware": version} for version in saved["firmware"]]
        for group, one in (("colors", "color"), ("speeds", "speed")):
            if isinstance(saved.get(group), dict):
                changes += [{"effect": effect, one: value} for effect, value in saved[group].items()]
        for effect, own in saved["lit"].items() if isinstance(saved.get("lit"), dict) else ():
            changes += [{"effect": effect, f"lit_{one}": value} for one, value in own.items()] if isinstance(own, dict) else []
        changes += [{"effect": DEFAULTS["effect"]}, {"effect": saved.get("effect")}]
        for change in changes:
            try:
                self.values = self.changed(change)
            except (ValueError, TypeError, AttributeError):
                pass

    def changed(self, change):
        """The settings after a change. Raises ValueError, changing nothing, if it isn't valid."""
        new = copy.deepcopy(self.values)
        if unknown := set(change) - CHANGES:
            raise ValueError(f"Unknown setting: {', '.join(sorted(unknown))}")
        if "playing" in change:
            new["playing"] = change["playing"] is True
        if "effect" in change:
            new["effect"] = self.find(change["effect"])
        effect = new["effect"]
        if "color" in change:  # colors and speeds are remembered for each effect
            if change["color"] == "default":
                new["colors"].pop(effect, None)
            elif effect not in PLAYABLE:
                raise ValueError("Your own effects have their own colors. Change them in the effects creator.")
            else:
                make(effect, change["color"])
                new["colors"][effect] = change["color"]
        if "speed" in change:
            new["speeds"][effect] = check_number("speed", change["speed"])
        lit = new["lit"].get(effect, {})  # how muted and selected buttons stand out, also for each effect
        if "lit_color" in change:
            if change["lit_color"] == "default":
                lit.pop("color", None)
            elif change["lit_color"] in ("darken", "brighten"):  # the effect's own colors, changed
                lit["color"] = change["lit_color"]
            else:
                color = hexed(parse_color(change["lit_color"]))
                lit["color"] = "darken" if color == "000000" else color
        if "lit_strength" in change:
            lit["strength"] = check_number("lit_strength", change["lit_strength"])
        if lit:
            new["lit"][effect] = lit
        else:
            new["lit"].pop(effect, None)
        for name in ("brightness", "updates"):
            if name in change:
                new[name] = check_number(name, change[name])
        if "firmware" in change:
            version = change["firmware"]
            if not isinstance(version, str) or not re.fullmatch(r"[0-9.]{1,30}", version):
                raise ValueError("That isn't a firmware version.")
            new["firmware"] = [v for v in new["firmware"] if v != version][-9:] + [version]
        if "mutes" in change:
            if change["mutes"] not in MUTES:
                raise ValueError(f"mutes must be one of: {', '.join(MUTES)}.")
            new["mutes"] = change["mutes"]
        return new

    def update(self, change):
        with self.lock:
            new = self.changed(change)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            partial = self.path.with_suffix(".tmp")
            partial.write_text(json.dumps(new, indent=2), encoding="utf-8")
            os.replace(partial, self.path)
            self.values = new

    def forget(self, effect):
        """For when an effect is deleted."""
        with self.lock:
            self.values["speeds"].pop(effect, None)
            self.values["lit"].pop(effect, None)
        self.update({"effect": DEFAULTS["effect"]} if self.values["effect"] == effect else {})

    def copy(self, effect, to):
        """A new version of an effect starts with the same settings."""
        with self.lock:
            for group in ("speeds", "lit"):
                if effect in self.values[group]:
                    self.values[group][to] = copy.deepcopy(self.values[group][effect])

    def now(self):
        """The settings for the chosen effect."""
        values = self.values
        effect = values["effect"]
        lit = values["lit"].get(effect, {})
        return {"playing": values["playing"], "effect": effect, "color": values["colors"].get(effect),
                "speed": values["speeds"].get(effect, 1), "brightness": values["brightness"],
                "mutes": values["mutes"], "updates": values["updates"],
                "lit_color": lit.get("color", ""), "lit_strength": lit.get("strength", 100)}
