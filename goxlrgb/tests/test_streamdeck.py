"""Works the Stream Deck plugin with a pretend Stream Deck, service and utility. Never contacts the real ones."""
import base64
import hashlib
import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time
import unittest
import urllib.parse
import xml.etree.ElementTree

from goxlrgb import ROOT
from goxlrgb.layers import STARTERS
from goxlrgb.library import Library
from test_goxlrgb import FakeUtility, Folder, wait_for

sys.path.insert(0, str(ROOT / "streamdeck"))
import pack  # noqa: E402

ID = pack.ID


class FakeDeck:
    """The Stream Deck program's side: one websocket, one plugin."""

    def __init__(self):
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.messages, self.error = [], None
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        self.sock, _ = self.listener.accept()
        file = self.sock.makefile("rb")
        headers = {}
        while (line := file.readline().strip()):
            name, _, value = line.decode().partition(": ")
            headers[name.lower()] = value
        accept = hashlib.sha1((headers["sec-websocket-key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
        self.sock.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          b"Sec-WebSocket-Accept: " + base64.b64encode(accept) + b"\r\n\r\n")
        try:
            while True:
                first, size = file.read(2)
                size &= 127
                if size == 126:
                    size, = struct.unpack(">H", file.read(2))
                mask = file.read(4)
                body = bytes(b ^ mask[i % 4] for i, b in enumerate(file.read(size)))
                if first & 15 == 1:
                    self.messages.append(json.loads(body))
        except (OSError, ValueError, struct.error):
            pass

    def send(self, event, key=None, action="effect", **payload):
        body = json.dumps({"event": event, "context": key, "action": f"{ID}.{action}", "payload": payload}).encode()
        size = bytes([len(body)]) if len(body) < 126 else b"\x7e" + struct.pack(">H", len(body))
        self.sock.sendall(b"\x81" + size + body)

    def last(self, event, key=None):
        found = [m for m in list(self.messages) if m["event"] == event and (key is None or m.get("context") == key)]
        return found[-1] if found else None

    def title(self, key):
        return (self.last("setTitle", key) or {"payload": {"title": None}})["payload"]["title"]

    def picture(self, key):
        image = self.last("setImage", key)["payload"]["image"]
        svg = urllib.parse.unquote(image.removeprefix("data:image/svg+xml;charset=utf8,"))
        xml.etree.ElementTree.fromstring(svg)
        return svg

    def close(self):
        self.listener.close()
        if hasattr(self, "sock"):
            self.sock.shutdown(socket.SHUT_RDWR)
            self.sock.close()


class StreamDeckTests(Folder):
    @classmethod
    def setUpClass(cls):
        pack.build()

    def setUp(self):
        super().setUp()
        self.fake = FakeUtility()
        self.addCleanup(self.fake.stop)
        self.own = Library(self.folder / "effects.json").save({**STARTERS["One color"], "name": "My <own> & only"})
        self.env = {**os.environ, "GOXLRGB_DATA": str(self.folder), "GOXLRGB_PORT": str(self.fake.server_port),
                    "GOXLRGB_PIPE": rf"\\.\pipe\GoXLRGB-test-deck-{os.getpid()}", "GOXLRGB_STARTUP": str(self.folder),
                    "GOXLRGB_TEST": "1"}
        self.deck = FakeDeck()
        self.plugin = subprocess.Popen([str(pack.BUILD / "GoXLRGBDeck.exe"), "-port", str(self.deck.port), "-pluginUUID", "PLUGIN",
                                        "-registerEvent", "registerPlugin", "-info", "{}"], env=self.env, cwd=pack.BUILD)
        self.addCleanup(self.plugin.wait)
        self.addCleanup(self.plugin.kill)
        self.addCleanup(self.rgb, "quit")
        wait_for(lambda: self.deck.messages)

    def rgb(self, *arguments):
        return subprocess.run([str(ROOT / "rgb.cmd"), *arguments], env=self.env, capture_output=True, text=True).stdout

    def add(self, key, action, **settings):
        self.deck.send("willAppear", key, action, settings=settings, controller="Keypad")

    def press(self, key, action, multi=False, **settings):
        self.deck.send("keyDown", key, action, settings=settings, isInMultiAction=multi)

    @property
    def settings(self):
        try:
            return json.loads((self.folder / "settings.json").read_text())
        except (OSError, ValueError):
            return {}

    def test_buttons(self):
        self.assertEqual(self.deck.messages[0], {"event": "registerPlugin", "uuid": "PLUGIN"})
        self.add("fire", "effect", effect="fire", title="Fire")
        self.add("mine", "effect", effect=self.own, title="My <own> & only")
        self.add("power", "power")
        self.add("next", "next")
        self.add("red", "color", color="#ff0000")
        self.add("up", "brightness")
        self.add("set", "brightness", way="set", amount="30")
        wait_for(lambda: self.deck.title("fire") == "Fire")
        time.sleep(2)
        self.assertIn("isn't running", self.rgb("status"))  # nothing starts until a button is pressed

        self.press("fire", "effect", effect="fire")
        wait_for(lambda: self.fake.frames, 20)
        wait_for(lambda: "#35D07F" in self.deck.picture("power"))
        wait_for(lambda: "stroke='#FFFFFF'" in self.deck.picture("fire"))
        self.assertNotIn("stroke='#FFFFFF'", self.deck.picture("mine"))
        self.assertEqual(self.deck.title("mine"), "My <own>\n& only")
        self.assertIsNone(self.deck.last("showAlert"))

        before = self.deck.picture("fire")
        self.press("red", "color", color="#ff0000")
        wait_for(lambda: self.settings["colors"] == {"fire": "#ff0000"})
        wait_for(lambda: "stroke='#FFFFFF'" in self.deck.picture("red"))
        wait_for(lambda: self.deck.picture("fire") != before)  # it shows the new color

        self.press("set", "brightness", way="set", amount="30")
        for _ in range(3):  # quick presses all count
            self.press("up", "brightness")
        wait_for(lambda: self.settings["brightness"] == 60)
        wait_for(lambda: self.deck.title("up") == "60%")
        self.assertEqual(self.deck.title("set"), "30%")

        self.press("fire", "effect", multi=True, effect="fire")  # in a multi action it never stops
        time.sleep(0.5)
        self.assertTrue(self.settings["playing"])
        self.press("fire", "effect", effect="fire")
        wait_for(lambda: not self.settings["playing"])
        self.press("power", "power")
        wait_for(lambda: self.settings["playing"])

        for _ in range(4):  # wave, snake, mash, then mine
            self.press("next", "next")
        wait_for(lambda: self.settings["effect"] == self.own)
        wait_for(lambda: "stroke='#FFFFFF'" in self.deck.picture("mine"))
        self.press("red", "color", color="#00ff00")  # it has its own colors
        wait_for(lambda: self.deck.last("showAlert", "red"))
        self.press("gone", "effect", effect="my-00000000")
        wait_for(lambda: self.deck.last("showAlert", "gone"))

        # Changes made elsewhere show up too.
        self.rgb("play", "flicker", "--brightness", "80")
        wait_for(lambda: self.deck.title("up") == "80%" and self.deck.title("next") == "Flicker")

        self.deck.send("sendToPlugin", "fire", "effect", want="effects")
        sent = wait_for(lambda: self.deck.last("sendToPropertyInspector", "fire"))
        self.assertIn({"name": self.own, "title": "My <own> & only"}, sent["payload"]["effects"])

        self.deck.send("strange")  # unknown or broken messages are ignored
        self.deck.send("didReceiveSettings", "red", "color", settings={"color": "'/><script>"})
        self.deck.send("willAppear", "odd", "effect", settings=None)
        wait_for(lambda: "script" not in self.deck.picture("red"))

        self.rgb("quit")
        wait_for(lambda: "#6A6A77" in self.deck.picture("power"), 15)
        time.sleep(3)
        self.assertIn("isn't running", self.rgb("status"))  # and it stays closed

        self.deck.close()  # Stream Deck closes
        self.assertEqual(self.plugin.wait(10), 0)

    def test_package(self):
        pack.pack()
        manifest = json.loads((pack.BUILD / "manifest.json").read_text(encoding="utf-8"))
        images = [manifest["Icon"], manifest["CategoryIcon"]]
        for action in manifest["Actions"]:
            images += [action["Icon"], action["States"][0]["Image"]]
        for image in images:
            self.assertTrue(any((pack.BUILD / f"{image}{end}").exists() for end in (".svg", ".png")), image)
        html = (pack.BUILD / "settings.html").read_text(encoding="utf-8")
        for action in manifest["Actions"]:
            self.assertIn(f'data-action="{action["UUID"].split(".")[-1]}"', html)


if __name__ == "__main__":
    unittest.main()
