"""The background service. It's the only thing that draws on the GoXLR, so effects can't clash.

It listens on a Windows named pipe, or a socket file on Linux, which nothing can use without the key in data/key.
"""
import functools
import json
import logging
import logging.handlers
import math
import os
import secrets
import threading
import time
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client, Listener

from . import CODE, DATA, VERSION, WINDOWS
from .effects import COLORABLE, COLORS, TITLES, hexed, lit, make, parse_color, sample
from .game import Game
from .layers import GROUPS, LOOK_GROUPS, LOOKS, MIXES, MOST_COLORS, MOST_LAYERS, STARTERS, Layers, Previews, clean, from_text, surprise, to_text
from .settings import PLAYABLE, Settings
from .utility import PORT, LitWatcher, Utility, UtilityError

KIND = "AF_PIPE" if WINDOWS else "AF_UNIX"
PIPE = os.environ.get("GOXLRGB_PIPE") or (  # tests use another one
    r"\\.\pipe\GoXLRGB" if WINDOWS else os.path.join(os.environ.get("XDG_RUNTIME_DIR") or str(DATA), "goxlrgb.sock"))
log = logging.getLogger("goxlrgb")
TESTED_FIRMWARE = ("1.5.1.901",)


def key():
    path = DATA / "key"
    if not path.exists():
        DATA.mkdir(parents=True, exist_ok=True)
        with open(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:  # only for this user
            file.write(secrets.token_hex(32).encode())
    return path.read_bytes()


# ---------------------------------------------------------------- drawing

def to_rgb(color):
    return tuple(int(color[i:i + 2], 16) / 255 for i in (0, 2, 4))


def pure(rgb):
    """The same color at full brightness."""
    top = max(rgb)
    return tuple(c / top for c in rgb) if top else rgb


@functools.lru_cache(16)
def main_color(effect, color, design=None):
    """The color an effect mostly shows. The design is JSON, as this needs something that can't change."""
    sample, total = Layers(json.loads(design)) if design else make(effect, color), [0, 0, 0]
    for step in range(20):
        for light in sample.frame(step / 4)["buttons"].values():
            total = [a + b for a, b in zip(total, to_rgb(light))]
    return pure(tuple(total))


def mute_color(profile_color, background):
    """The profile's mute color, unless it would blend into the effect."""
    for color in (profile_color, (1, 1, 1), (1, 0, 0)):
        if max(color) > 0.3 and math.dist(pure(color), background) > 0.6:
            return pure(color)
    return 1, 1, 1


def dim(value, scale):
    if isinstance(value, dict):
        return {k: dim(v, scale) for k, v in value.items()}
    if isinstance(value, list):
        return [dim(v, scale) for v in value]
    return lit(c * scale for c in to_rgb(value)) if isinstance(value, str) else value


def finish(frame, look, lit_buttons, background, brightness, now, color="", strength=100):
    """Apply the brightness, and the look of muted and selected buttons, to an effect's frame. Without a color of your
    own, each button uses the profile's. Less strength mixes in more of the effect."""
    if brightness < 100:
        frame = dim(frame, brightness / 100)
    frame["cover_lit_buttons"] = look != "normal"
    if look == "join":
        for button, (own, flashing) in lit_buttons.items():
            # Follow the effect's light and dark, but never get too dark to see.
            under = to_rgb(frame["buttons"][button])
            level = 0.45 + 0.55 * max(under)
            over = to_rgb(color) if color else mute_color(own, background)
            if flashing and now * 2 % 2 >= 1:
                if not any(over):
                    continue  # black flashes between darker and not
                level *= 0.2
            frame["buttons"][button] = lit(u + (c * level - u) * strength / 100 for c, u in zip(over, under))
    return frame


# ---------------------------------------------------------------- the service

def firmware_version(mixer):
    parts = mixer["hardware"].get("versions", {}).get("firmware") or []
    return ".".join(str(part) for part in parts if part is not None) or "0"


class Preview:
    """What the effects creator is showing. It has its own clock, so it also works without a GoXLR."""

    def __init__(self):
        self.effect, self.seconds, self.last, self.paused = None, 0, time.perf_counter(), False
        self.lock = threading.Lock()

    def change(self, design, keys, paused):
        with self.lock:
            if self.effect:
                self.effect.change(design, keys)
            else:
                self.effect = Layers(design, keys)
            self.paused = paused

    def now(self):
        with self.lock:
            now = time.perf_counter()
            passed, self.last = min(now - self.last, 0.4), now
            if not self.paused:
                self.seconds += passed
            return self.effect.frame(self.seconds)


class Service:
    def __init__(self, settings=None, port=PORT, retry=2):
        self.settings, self.port, self.retry = settings or Settings(), port, retry
        self.library = self.settings.library
        self.changed, self.idle = threading.Event(), threading.Event()
        self.lock = threading.Lock()
        self.holds, self.quitting = 0, False
        self.revision = 0  # goes up whenever look() may answer differently
        self.utility = self.watcher = self.serial = None
        self.firmware = ""  # the connected GoXLR's
        self.state, self.fps = "stopped", 0
        self.game = self.player = None  # the player is the connection that started the game
        self.preview = self.editor = None  # what the creator is showing, and its connection
        self.pickers = {}  # the look pickers that are open, by connection
        self.shown = None  # the last frame the GoXLR got
        self.page = None  # on Linux, the web page

    def say(self, state):
        if state != self.state:
            log.info(state)
        self.state = state

    def connect(self):
        self.utility = Utility(self.port)
        mixers = self.utility.mixers()
        full = [s for s, m in mixers.items() if m["hardware"]["device_type"] == "Full"]
        if not full:
            raise UtilityError("No full-size GoXLR is connected")
        # Other versions probably work, but the user decides, as nobody has tried them.
        self.firmware = firmware_version(mixers[full[0]])
        if self.firmware not in (*TESTED_FIRMWARE, *self.settings.values["firmware"]):
            raise UtilityError(f"Untested firmware {self.firmware}")
        self.serial = full[0]
        # Make sure frames are accepted first, so waiting doesn't open a live feed on every try.
        self.utility.light(self.serial, {})
        self.watcher = LitWatcher(self.port, self.serial)
        self.watcher.start()

    def disconnect(self):
        """Give the lights back to the profile."""
        if self.serial and self.utility.conn:  # no connection means the utility is already gone
            try:
                self.utility.light(self.serial, None)
            except UtilityError:
                pass  # it goes back by itself when frames stop
        if self.watcher:
            self.watcher.close()
        if self.utility:
            self.utility.close()
        self.utility = self.watcher = self.serial = self.shown = None
        self.fps = 0

    def run(self):
        effect = playing = None
        seconds = last = due = since = 0
        sent = 0
        while not self.quitting:
            wanted, game, preview = self.settings.now(), self.game, self.preview
            if self.holds or not (wanted["playing"] or game or preview):
                self.disconnect()
                self.say("paused for another program" if self.holds else "stopped")
                self.idle.set()
                self.changed.wait()
                self.changed.clear()
                continue
            self.idle.clear()
            try:
                design = self.library.designs.get(wanted["effect"])
                if (wanted["effect"], wanted["color"], design) != playing:
                    playing = wanted["effect"], wanted["color"], design
                    effect, seconds = Layers(design) if design else make(*playing[:2]), 0
                if not self.utility:
                    self.connect()
                    last = due = since = time.perf_counter()
                    sent = 0
                if self.watcher.error:
                    raise UtilityError(self.watcher.error)
                now = time.perf_counter()
                # After a stall, carry on from where the effect was instead of jumping ahead.
                passed = min(now - last, 0.4)
                last = now
                if game:
                    game.advance(passed)
                    frame = finish(game.frame(), "cover", {}, None, wanted["brightness"], now)
                elif preview:
                    frame = finish(preview.now(), "cover", {}, None, wanted["brightness"], now)
                else:
                    seconds += passed * wanted["speed"] * effect.speed
                    frame = finish(effect.frame(seconds), wanted["mutes"], self.watcher.lit, self.main(),
                                   wanted["brightness"], now, wanted["lit_color"], wanted["lit_strength"])
                self.utility.light(self.serial, frame)
                self.shown = frame
                self.say("playing")
                sent += 1
                if now - since >= 5:
                    self.fps, sent, since = sent / (now - since), 0, now
                due = max(due + 1 / wanted["updates"], now)
                time.sleep(max(0, due - time.perf_counter()))
            except UtilityError as error:
                self.disconnect()
                self.say(f"waiting: {error}")
                # The GoXLR is usually ready within a second or two of starting up.
                self.changed.wait(0.25 if "starting up" in str(error) else self.retry)
                self.changed.clear()
        self.disconnect()
        self.say("closed")

    # ------------------------------------------------ requests from other programs

    def main(self):
        """The main color of the chosen effect."""
        now = self.settings.now()
        design = self.library.designs.get(now["effect"])
        return main_color(now["effect"], now["color"], json.dumps(design) if design else None)

    def look(self):
        """What there is to choose from."""
        revision = self.revision
        colors = self.settings.values["colors"]
        effects = [{"name": n, "title": TITLES[n], "colorable": n in COLORABLE, "own": False,
                    "sample": sample(n, colors.get(n))} for n in TITLES if n in PLAYABLE]
        effects += [{"name": n, "title": design["name"], "colorable": False, "own": True,
                     "sample": Layers(design).sample()} for n, design in self.library.designs.items()]
        return {"code": CODE, "version": VERSION, "revision": revision, "effects": effects,
                "swatches": [{"name": n, "hex": hexed(c)} for n, c in COLORS.items()]}

    def create(self, command, request, connection):
        """The effects creator's requests."""
        if command == "creator":
            return {"groups": [{"title": t, "lights": lights} for t, lights in GROUPS.items()],
                    "looks": [{"name": n, **look} for n, look in LOOKS.items()], "look_groups": LOOK_GROUPS,
                    "mixes": [{"name": n, "title": t} for n, t in MIXES.items()],
                    "starters": [{"title": t, "design": design} for t, design in STARTERS.items()],
                    "most_layers": MOST_LAYERS, "most_colors": MOST_COLORS}
        if command == "design":
            design = self.library.designs.get(request["effect"])
            if not design:
                raise ValueError("That effect has been deleted.")
            return {"design": design}
        if command == "preview":
            if request["design"] is None:
                if self.editor is connection:
                    self.preview = self.editor = None
            else:
                design = clean(request["design"], named=False)
                preview = self.preview if self.editor is connection and self.preview else Preview()
                preview.change(design, request.get("keys"), request.get("paused") is True)
                self.preview, self.editor = preview, connection
            self.changed.set()
            return {}
        if command == "save":
            design = clean(request["design"])
            if request.get("as_new") is True:  # a copy can keep the original's name, and gets a number
                design["name"] = self.library.free_name(design["name"])
            effect = self.library.save(design, request.get("effect"))
            if request.get("like"):
                self.settings.copy(request["like"], effect)
            self.settings.update({"effect": effect, "playing": True})
            self.revision += 1
            self.changed.set()
            return {"effect": effect, "design": self.library.designs[effect]}
        if command == "delete":
            self.library.delete(request["effect"])
            self.settings.forget(request["effect"])
            self.revision += 1
            self.changed.set()
            return {}
        if command == "copy":
            return {"text": to_text(request["design"])}
        if command == "surprise":
            design = surprise()
            return {"design": {**design, "name": self.library.free_name(design["name"])}}
        if command == "paste":
            design = from_text(request["text"])
            return {"design": {**design, "name": self.library.free_name(design["name"])}}

    def answer(self, request, connection=None):
        command = request.get("command")
        if command == "previews":  # the look picker opened or closed. It gets its strips with each status.
            if request["colors"] is None:
                self.pickers.pop(connection, None)
            else:
                self.pickers[connection] = Previews(request["colors"])
            return {}
        if command in ("creator", "design", "preview", "save", "delete", "copy", "paste", "surprise"):
            return self.create(command, request, connection)
        if command == "look":
            return self.look()
        if command == "page":
            if not self.page:
                raise ValueError("The page isn't available.")
            return {"address": self.page.invite()}
        if command == "game":
            self.game, self.player = (Game(), connection) if request["on"] else (None, None)
            self.changed.set()
        elif command == "key":
            if self.game and self.player is connection:
                self.game.press(request["key"])
                if self.game.over:
                    self.game = self.player = None
                    self.changed.set()
            return {}
        elif command == "set":
            self.settings.update(request["change"])
            if "color" in request["change"]:
                self.revision += 1
            self.changed.set()
        elif command == "quit":
            self.quitting = True
            self.changed.set()
        elif command != "status":
            raise ValueError(f"Unknown command: {command!r}")
        now, watcher, game, preview = self.settings.now(), self.watcher, self.game, self.preview
        color = now["color"]
        reply = {"state": self.state, "fps": round(self.fps, 1), **now,
                 "title": self.settings.title(now["effect"]), "revision": self.revision,
                 "firmware": self.firmware, "untested": bool(self.serial) and self.firmware not in TESTED_FIRMWARE,
                 "hex": hexed(parse_color(color)) if color else "",
                 "main": hexed(self.main()),
                 "game": {"score": game.score, "paused": game.paused} if game else None}
        picker = self.pickers.get(connection)
        if picker:
            reply["previews"] = picker.frame(time.perf_counter())
        if request.get("frame"):
            # The creator shows its effect even without a GoXLR.
            reply["frame"] = self.shown or (preview.now() if preview else None)
            if watcher and not watcher.error:
                reply["channels"], reply["volumes"] = watcher.channels, watcher.volumes
        return reply

    def serve(self, listener):
        while not self.quitting:
            try:
                connection = listener.accept()
            except (OSError, EOFError, AuthenticationError):
                time.sleep(0.05)
                continue
            threading.Thread(target=self.talk, args=(connection,), daemon=True).start()

    def talk(self, connection):
        with connection:
            try:
                while True:
                    request = json.loads(connection.recv_bytes(1 << 16))
                    if request.get("command") == "hold":
                        self.hold(connection)
                        return
                    try:
                        reply = self.answer(request, connection)
                    except (ValueError, TypeError, KeyError, AttributeError) as error:
                        reply = {"error": str(error)}
                    connection.send_bytes(json.dumps(reply).encode())
            except (OSError, EOFError, ValueError, AttributeError):
                pass
            finally:
                self.left(connection)

    def left(self, connection):
        """A window closed, so stop what only it was using."""
        self.pickers.pop(connection, None)
        if self.player is connection:
            self.game = self.player = None
            self.changed.set()
        if self.editor is connection:
            self.preview = self.editor = None
            self.changed.set()

    def hold(self, connection):
        """Leave the lights alone until the other program hangs up, however it ends."""
        with self.lock:
            self.holds += 1
        self.changed.set()
        try:
            self.idle.wait(5)
            connection.send_bytes(b'{"ok": true}')
            connection.recv_bytes()
        finally:
            with self.lock:
                self.holds -= 1
            self.changed.set()


def listen(pipe=PIPE):
    """Where other programs connect, or None if a service is already running."""
    secret = key()
    if not WINDOWS:
        # A service that was killed leaves its socket file behind. The lock goes away by itself.
        import fcntl
        global lock
        os.makedirs(os.path.dirname(pipe), exist_ok=True)
        lock = open(pipe + ".lock", "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return None
        if os.path.exists(pipe):
            os.unlink(pipe)
    try:
        return Listener(pipe, KIND, authkey=secret)
    except PermissionError:
        if WINDOWS:
            return None
        raise


def quit_when_told(service):
    """Give the lights back when signing out. Python only runs a signal's handler once its main thread does something,
    and that one may be waiting, so another thread watches for it."""
    import signal
    import socket
    ours, theirs = socket.socketpair()
    theirs.setblocking(False)
    signal.signal(signal.SIGTERM, lambda *_: None)
    signal.set_wakeup_fd(theirs.fileno(), warn_on_full_buffer=False)

    def watch():
        while signal.SIGTERM not in ours.recv(16):
            pass
        service.answer({"command": "quit"})

    service.signals = ours, theirs  # these have to stay open
    threading.Thread(target=watch, daemon=True).start()


def main():
    listener = listen()
    if not listener:
        print("The GoXLRGB service is already running.")
        return 1
    handler = logging.handlers.RotatingFileHandler(DATA / "service.log", maxBytes=256 * 1024,
                                                   backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.info("started")
    service = Service()
    if not WINDOWS:
        quit_when_told(service)
        from .page import open_page
        service.page = open_page(service)
    threading.Thread(target=service.serve, args=(listener,), daemon=True).start()
    try:
        service.run()
    except KeyboardInterrupt:
        service.disconnect()
    except Exception:
        log.exception("stopped by an unexpected error")
        service.disconnect()
        raise
    return 0


def connect(pipe=PIPE):
    """A connection to the running service, or None."""
    try:
        return Client(pipe, KIND, authkey=key())
    except (FileNotFoundError, ConnectionRefusedError):
        return None


def ask(connection, command, **details):
    connection.send_bytes(json.dumps({"command": command, **details}).encode())
    return json.loads(connection.recv_bytes())


def hold():
    """Pause the service while this process draws. Close the result when done. None if it isn't running."""
    connection = connect()
    if connection:
        ask(connection, "hold")
    return connection
