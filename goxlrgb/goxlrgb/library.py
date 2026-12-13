"""The effects you've made. Saved in data/effects.json after every change."""
import json
import os
import re
import secrets
import shutil
import threading

from . import DATA
from .effects import TITLES
from .layers import LONGEST_NAME, clean

MOST = 100


class Library:
    def __init__(self, path=None):
        self.path = path or DATA / "effects.json"
        self.lock = threading.Lock()
        self.designs = {}  # by an id that stays the same when the name changes
        try:
            saved, bad = json.loads(self.path.read_text(encoding="utf-8")), False
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            saved, bad = {}, True
        for effect, design in saved.items() if isinstance(saved, dict) else ():
            try:
                self.designs[effect] = clean(design)
            except ValueError:
                bad = True
        if bad or not isinstance(saved, dict):  # keep what couldn't be read, as the next save would lose it
            shutil.copy2(self.path, self.path.with_suffix(".unreadable.json"))

    def write(self, designs):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        partial = self.path.with_suffix(".tmp")
        partial.write_text(json.dumps(designs, indent=1), encoding="utf-8")
        os.replace(partial, self.path)
        self.designs = designs

    def taken(self, name, effect=None):
        others = [d["name"] for e, d in self.designs.items() if e != effect]
        return name.casefold() in {n.casefold() for n in (*TITLES, *TITLES.values(), *others)}

    def free_name(self, name):
        """The name, with the next number if it's taken."""
        name, number = name or "My effect", 1
        free = name
        if self.taken(free):
            name = re.sub(r" \d+$", "", name)  # "Red 2" becomes "Red 3", not "Red 2 2"
        while self.taken(free):
            number += 1
            ending = f" {number}"
            free = name[:LONGEST_NAME - len(ending)] + ending
        return free

    def save(self, design, effect=None):
        """Save over an effect, or as a new one. Returns its id."""
        design = clean(design)
        with self.lock:
            if effect is not None and effect not in self.designs:
                raise ValueError("That effect has been deleted.")
            if self.taken(design["name"], effect):
                raise ValueError(f"There's already an effect called {design['name']}.")
            if effect is None:
                if len(self.designs) >= MOST:
                    raise ValueError(f"You can have up to {MOST} effects of your own.")
                effect = f"my-{secrets.token_hex(4)}"
            self.write({**self.designs, effect: design})
        return effect

    def delete(self, effect):
        with self.lock:
            if effect not in self.designs:
                raise ValueError("That effect has already been deleted.")
            self.write({e: d for e, d in self.designs.items() if e != effect})
