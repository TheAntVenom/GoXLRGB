"""Snake, steered by you, on the GoXLR's lights. You can't lose."""
import math
import random

from .effects import PLACES, build, lit

DIRECTIONS = {"up": (0, 1), "down": (0, -1), "left": (-1, 0), "right": (1, 0)}
GREEN, WHITE, RED = (0, 0.3, 0.02), (1, 1, 1), (1, 0, 0)


def next_light(name, direction):
    """The closest light that way, or wrap around to the far side of the device."""
    (x, y), (dx, dy) = PLACES[name], DIRECTIONS[direction]
    best = None
    for wrap in (0, 11):
        for other, (ox, oy) in PLACES.items():
            ahead = (ox - x) * dx + (oy - y) * dy + wrap
            aside = abs((ox - x) * dy) + abs((oy - y) * dx)
            if other == name or ahead < 0.05 or (not wrap and aside > ahead * 1.5):
                continue
            cost = ahead + 4 * aside
            if best is None or cost < best[0]:
                best = cost, other
        if best:
            return best[1]


MOVES = {(name, d): next_light(name, d) for name in PLACES for d in DIRECTIONS}


def blend(a, b, amount):
    return tuple(x + (y - x) * amount for x, y in zip(a, b))


class Game:
    def __init__(self, seed=None):
        self.random = random.Random(seed)
        self.body = [("A", 0)]  # head first
        self.direction, self.turns = "up", []
        self.length, self.score, self.pace = 6, 0, 7
        self.paused = self.over = False
        self.wait, self.flash, self.clock = 0, 0, 0
        self.place_food()

    def place_food(self):
        self.food = self.random.choice([n for n in PLACES if n not in self.body])

    def press(self, key):
        if key in DIRECTIONS:
            self.paused = False
            # Remember two quick turns, but ignore a held key repeating itself.
            if key != (self.turns[-1] if self.turns else self.direction) and len(self.turns) < 2:
                self.turns.append(key)
        elif key == "pause":
            self.paused = not self.paused
        elif key == "faster":
            self.pace = min(self.pace * 1.25, 20)
        elif key == "slower":
            self.pace = max(self.pace / 1.25, 2)
        elif key == "quit":
            self.over = True

    def advance(self, seconds):
        self.clock += seconds
        self.flash = max(0, self.flash - seconds)
        if self.paused:
            return
        self.wait -= seconds
        while self.wait <= 0:
            self.hop()

    def hop(self):
        if self.turns:
            self.direction = self.turns.pop(0)
        head = self.body[0]
        new = MOVES[head, self.direction]
        # Lights that are farther apart take longer, within reason.
        distance = min(max(math.dist(PLACES[head], PLACES[new]), 0.38), 1.4)
        self.wait += distance / self.pace
        self.body = [new, *self.body][:self.length]
        if new == self.food:
            self.score += 1
            self.length = min(self.length + 2, 40)
            self.flash = 0.25
            self.place_food()

    def frame(self):
        back = blend(GREEN, (0.1, 1, 0.2), self.flash * 2)
        colors = dict.fromkeys(PLACES, back)
        colors[self.food] = blend((0.45, 0, 0), RED, 0.5 + 0.5 * math.sin(self.clock * 9))
        for i in range(len(self.body) - 1, -1, -1):  # head last, so it's always on top
            colors[self.body[i]] = blend(back, WHITE, 0.08 + 0.92 * (1 - i / self.length) ** 2.5)
        return build(lambda name: lit(colors[name]), cover=True)
