"""The web page: GoXLRGB's app on Linux. The service shows it, only to this PC.

Other websites and other users of this PC mustn't control the lights, so every request needs a key. The address the app
opens with has a code that works once, as other programs can see it. The page trades it for the key, and remembers that.
"""
import hmac
import json
import logging
import os
import platform
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .service import key

PORT = int(os.environ.get("GOXLRGB_PAGE_PORT") or 14565)
FOLDER = Path(__file__).resolve().parent / "web"
FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"),
         "/creator.js": ("creator.js", "text/javascript; charset=utf-8"), "/device.js": ("device.js", "text/javascript; charset=utf-8"),
         "/style.css": ("style.css", "text/css; charset=utf-8"), "/icon.png": ("icon.png", "image/png")}
HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
           "Cross-Origin-Resource-Policy": "same-origin",
           "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
                                      "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}
MOST = 1 << 16  # bytes in a request
log = logging.getLogger("goxlrgb")


class Session:
    """One open page. The service treats it like a window's connection."""

    def __init__(self):
        self.visible, self.wake = True, threading.Event()


class Page(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, service, port=PORT, startup=None):
        super().__init__(("127.0.0.1", port), Handler)
        if startup is None:
            from . import startup_linux as startup
        self.service, self.startup = service, startup
        self.key = hmac.new(key(), b"GoXLRGB page", "sha256").hexdigest()
        self.hosts = {f"{name}:{self.server_port}" for name in ("127.0.0.1", "localhost")}
        self.codes, self.sessions, self.lock = {}, {}, threading.Lock()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, request, client_address):
        pass  # a page that closed

    def invite(self):
        """An address that opens the page once, within a minute or so."""
        code, now = secrets.token_urlsafe(24), time.monotonic()
        with self.lock:
            self.codes = {c: t for c, t in self.codes.items() if t > now}
            self.codes[code] = now + 90
        return f"http://127.0.0.1:{self.server_port}/#{code}"

    def trade(self, code):
        with self.lock:
            return isinstance(code, str) and self.codes.pop(code, 0) > time.monotonic()

    def starting(self):
        return {"on": self.startup.is_on(), "in_the_way": bool(self.startup.originals())}

    def system(self):
        try:
            return platform.freedesktop_os_release()["PRETTY_NAME"]
        except (OSError, KeyError, AttributeError):
            return platform.system()

    def answer(self, request, session):
        """What only the page needs. The service answers the rest."""
        command = request.get("command")
        if command == "visible":
            session.visible = request["on"] is True
            session.wake.set()
            return {}
        if command == "utility":
            self.startup.start_utility()
            return {}
        if command == "startup":
            if request["on"] is True:
                self.startup.turn_on(replace=request.get("replace") is True)
            else:
                self.startup.turn_off()
            return self.starting()
        if command in ("hold", "quit", "page"):
            raise ValueError("The page can't do that.")
        return self.service.answer(request, session)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True  # otherwise answers wait up to 40 ms on Linux
    timeout = 60

    def log_message(self, *args):
        pass

    def send(self, code, body, kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def refuse(self, code=403):
        self.close_connection = True
        self.send(code, b'{"error": "refused"}')

    def local(self):
        """Websites can't pretend to be this page, not even with a name that leads to this PC."""
        origin = self.headers.get("Origin")
        return (self.headers.get("Host") in self.server.hosts
                and (origin is None or origin.removeprefix("http://") in self.server.hosts))

    def do_GET(self):
        if not self.local():
            return self.refuse()
        if self.path not in FILES:
            return self.refuse(404)
        name, kind = FILES[self.path]
        self.send(200, (FOLDER / name).read_bytes(), kind)

    def do_POST(self):
        if not self.local() or self.headers.get("Content-Type") != "application/json":
            return self.refuse()
        try:
            size = int(self.headers.get("Content-Length", ""))
            if not 0 <= size <= MOST:
                raise ValueError
            request = json.loads(self.rfile.read(size))
            if not isinstance(request, dict):
                raise ValueError
        except ValueError:
            return self.refuse(400)
        server = self.server
        if self.path == "/open":
            if not server.trade(request.get("code")):
                return self.refuse()
            return self.send(200, json.dumps({"key": server.key}).encode())
        if not hmac.compare_digest(self.headers.get("X-GoXLRGB-Key", "").encode("latin-1"), server.key.encode()):
            return self.refuse()
        if self.path == "/live":
            return self.live()
        session = server.sessions.get(request.pop("session", None))
        if self.path != "/ask" or not session:
            return self.refuse(404)
        try:
            reply = server.answer(request, session)
        except (ValueError, TypeError, KeyError, AttributeError, OSError) as error:
            reply = {"error": str(error)}
        self.send(200, json.dumps(reply).encode())

    def live(self):
        """What's happening, a line at a time for as long as the page is open."""
        server, session, name = self.server, Session(), secrets.token_hex(8)
        service = server.service
        self.close_connection = True
        self.connection.settimeout(10)  # a page that stopped reading
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        for header, value in HEADERS.items():
            self.send_header(header, value)
        self.send_header("Connection", "close")
        self.end_headers()
        server.sessions[name] = session
        try:
            self.line({"session": name, "creator": service.answer({"command": "creator"}), "startup": server.starting(),
                       "system": server.system(), "can_start": server.startup.CUSTOM.exists()})
            revision = None
            while not service.quitting:
                if service.revision != revision:
                    look = service.look()
                    revision = look["revision"]
                    self.line({"look": look})
                self.line({"status": service.answer({"command": "status", "frame": session.visible}, session)})
                session.wake.wait(1 / 30 if session.visible else 1)
                session.wake.clear()
        except OSError:
            pass
        finally:
            server.sessions.pop(name, None)
            service.left(session)

    def line(self, data):
        self.wfile.write(json.dumps(data, separators=(",", ":")).encode() + b"\n")


def open_page(service):
    """The page at its usual address, so a bookmark works. If something else has that, at any free one."""
    for port in (PORT, 0):
        try:
            return Page(service, port)
        except OSError as error:
            log.info(f"the page can't use port {port}: {error}")
    return None
