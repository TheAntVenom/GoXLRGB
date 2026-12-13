"""Talks to the GoXLR Utility's local API."""
import base64
import http.client
import json
import os
import socket
import struct
import threading

HOST = "127.0.0.1"
PORT = int(os.environ.get("GOXLRGB_PORT") or 14564)  # tests use another one


class UtilityError(Exception):
    pass


class Utility:
    def __init__(self, port=PORT):
        self.port, self.conn = port, None

    def request(self, data):
        # The utility drops idle connections, so a kept one gets a second try with a new one.
        for kept in ((True, False) if self.conn else (False,)):
            try:
                if not kept:
                    self.close()
                    self.conn = http.client.HTTPConnection(HOST, self.port, timeout=3)
                self.conn.request("POST", "/api/command", json.dumps(data),
                                  {"Content-Type": "application/json"})
                response = self.conn.getresponse()
                body = response.read()
                break
            except (OSError, http.client.HTTPException) as error:
                self.close()
                if not kept:
                    raise UtilityError("The GoXLR Utility isn't running") from error
        if response.status != 200:
            if "SetLiveLighting" in data:
                raise UtilityError("The GoXLR Utility that's running isn't the custom one")
            raise UtilityError(f"The utility answered HTTP {response.status}")
        try:
            reply = json.loads(body)
        except ValueError as error:
            raise UtilityError("The utility sent something unreadable") from error
        if isinstance(reply, dict) and "Error" in reply:
            raise UtilityError(f"The utility said: {reply['Error']}")
        return reply

    def mixers(self):
        try:
            return self.request("GetStatus")["Status"]["mixers"]
        except (KeyError, TypeError) as error:
            raise UtilityError("The utility's status wasn't in the expected format") from error

    def light(self, serial, frame):
        self.request({"SetLiveLighting": [serial, frame]})

    def close(self):
        if self.conn:
            self.conn.close()
        self.conn = None


def find_lit(mixer):
    """Muted and selected buttons as {name: ((r, g, b), flashing)}, in the profile's own colors."""
    on = {}  # whether each one flashes
    states = {f"Fader{i}Mute": mixer["fader_status"][f]["mute_state"] for i, f in enumerate("ABCD", 1)}
    states["Cough"] = mixer["cough_button"]["state"]
    for button, state in states.items():
        if state != "Unmuted":
            on[button] = state == "MutedToAll"
    if effects := mixer.get("effects"):
        on[f"EffectSelect{effects['active_preset'][-1]}"] = False
        for button, part in (("EffectFx", effects), ("EffectMegaphone", effects["current"]["megaphone"]),
                             ("EffectRobot", effects["current"]["robot"]),
                             ("EffectHardTune", effects["current"]["hard_tune"])):
            if part["is_enabled"]:
                on[button] = False
    if sampler := mixer.get("sampler"):
        bank = sampler["active_bank"]
        on[f"SamplerSelect{bank}"] = False
        if sampler["clear_active"]:
            on["SamplerClear"] = True
        for pad, state in sampler["banks"][bank].items():
            if state["is_playing"] or state["is_recording"]:
                on[f"Sampler{pad}"] = state["is_recording"]

    lit, lighting = {}, mixer["lighting"]
    for button, flashing in on.items():
        # The sampler's pads use the colors of the chosen bank.
        colors = lighting["buttons"].get(button) or lighting["sampler"][
            button if button.startswith("SamplerSelect") else f"SamplerSelect{mixer['sampler']['active_bank']}"]
        color = colors["colours"]["colour_one"]
        lit[button] = tuple(int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)), flashing
    return lit


class LitWatcher(threading.Thread):
    """Keeps `lit` up to date from the utility's live feed. `error` is set if it stops."""
    WATCHED = ("/fader_status", "/cough_button", "/lighting", "/profile_name", "/active_preset", "/is_enabled", "/active_bank",
               "/clear_active", "/is_playing", "/is_recording")

    def __init__(self, port, serial):
        super().__init__(daemon=True)
        self.serial, self.utility = serial, Utility(port)
        self.error, self.closing = None, False
        try:
            self.sock = socket.create_connection((HOST, port), timeout=5)
        except OSError as error:
            raise UtilityError("The GoXLR Utility isn't running") from error
        try:
            self.connect(port)
            self.refresh()
        except OSError as error:
            self.close()
            raise UtilityError("The utility's live feed isn't available") from error
        except UtilityError:
            self.close()
            raise

    def connect(self, port):
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET /api/websocket HTTP/1.1\r\nHost: {HOST}:{port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                           "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        self.file = self.sock.makefile("rb")
        if b" 101 " not in self.file.readline():
            raise OSError("live feed refused")
        while self.file.readline() not in (b"\r\n", b""):
            pass
        self.sock.settimeout(None)

    def refresh(self):
        mixer = self.utility.mixers().get(self.serial)
        if mixer is None:
            raise UtilityError("The GoXLR was disconnected")
        try:
            self.lit = find_lit(mixer)
            self.channels = {f: mixer["fader_status"][f]["channel"] for f in "ABCD"}
            self.volumes = dict(mixer["levels"]["volumes"])
        except (KeyError, TypeError, ValueError) as error:
            raise UtilityError("The utility's status wasn't in the expected format") from error

    def read(self, size):
        data = self.file.read(size)
        if len(data) != size:
            raise OSError("live feed closed")
        return data

    def run(self):
        message = b""
        try:
            while True:
                first, size = self.read(2)
                if size == 126:
                    size, = struct.unpack(">H", self.read(2))
                elif size == 127:
                    size, = struct.unpack(">Q", self.read(8))
                body, kind = self.read(size), first & 15
                if kind == 8:
                    raise OSError("live feed closed")
                if kind == 9:  # ping: answer with a pong (an all-zero mask is allowed)
                    self.sock.sendall(bytes((0x8A, 0x80 | len(body))) + bytes(4) + body)
                if kind > 2:
                    continue
                message += body
                if first & 0x80:
                    if self.matters(json.loads(message)):
                        self.refresh()
                    message = b""
        except (OSError, ValueError, UtilityError) as error:
            if not self.closing:
                self.error = str(error)

    def matters(self, message):
        data = message.get("data")
        changes = data.get("Patch", []) if isinstance(data, dict) else []
        for change in changes:  # these come quickly while a fader moves, so they're used directly
            if "/levels/volumes/" in change["path"]:
                self.volumes[change["path"].rsplit("/", 1)[1]] = change["value"]
        # A short path means a whole device came or went.
        return any(c["path"].startswith("/mixers")
                   and (c["path"].count("/") < 3 or any(w in c["path"] for w in self.WATCHED))
                   for c in changes)

    def close(self):
        self.closing = True
        try:
            self.sock.sendall(b"\x88\x80" + bytes(4))  # say goodbye, so the utility forgets us
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()
        self.utility.close()
