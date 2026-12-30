"""Basys 3 gesture pad. Local page with a loopback-only link to the board."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import argparse
import json
import secrets
import sys
import threading
import time
import webbrowser

from controller import Controller

ROOT = Path(__file__).resolve().parent
ASSETS = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/vision.js": ("vision.js", "text/javascript"), "/app.js": ("app.js", "text/javascript")}


class Pad(ThreadingHTTPServer):
    def __init__(self, port=None):
        super().__init__(("127.0.0.1", 0), Page)
        self.origin = "http://127.0.0.1:%s" % self.server_port
        self.token = secrets.token_urlsafe(24)
        self.url = self.origin + "/#" + self.token
        self.last_contact = time.monotonic()
        self.lock = threading.Lock()
        self.control = Controller()
        self.port_choice = port

    def service_actions(self):
        with self.lock:
            age = time.monotonic() - self.last_contact
            if self.control.armed and age > 2:
                self.control.disarm()
            if self.control.link and age > 30:
                self.control.disconnect()

    def api(self, data):
        ctl = self.control
        now = time.monotonic()
        if now - self.last_contact > 2 and ctl.armed:
            ctl.disarm()
        self.last_contact = now
        verb = data.get("op")
        out = {}
        if verb == "frame":
            out = ctl.frame(data.get("state"), data.get("x"))
        elif verb == "teach":
            ctl.teach(data.get("templates"))
        elif verb == "connect":
            ctl.connect(self.port_choice)
        elif verb == "disconnect":
            ctl.disconnect()
        elif verb == "arm":
            ctl.arm()
        elif verb == "disarm":
            ctl.disarm()
        elif verb == "reset":
            ctl.disarm()
            ctl.templates = []
        elif verb == "stop":
            ctl.disconnect()
            ctl.templates = []
        elif verb != "status":
            raise ValueError("Unknown operation.")
        return dict(**out, port=ctl.port, armed=ctl.armed)


class Page(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def respond(self, code, data, mime="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Permissions-Policy", "camera=(self), microphone=()")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionError, TimeoutError):
            pass

    def local(self):
        return self.headers.get("Host") == self.server.origin[7:]

    def do_GET(self):
        if not self.local() or self.path not in ASSETS:
            return self.respond(404, {})
        name, mime = ASSETS[self.path]
        self.respond(200, (ROOT/name).read_bytes(), mime)

    def do_POST(self):
        if (not self.local() or self.path != "/api" or
                self.headers.get("Origin") != self.server.origin or
                self.headers.get("Content-Type") != "application/json" or
                self.headers.get("X-Pad") != self.server.token):
            return self.respond(403, {"error": "Open the full address printed by start.cmd."})
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            if not 1 <= size <= 4096:
                raise ValueError("Unexpected request size.")
            data = json.loads(self.rfile.read(size))
            if type(data) is not dict:
                raise ValueError("Expected an object.")
        except (OSError, ValueError) as exc:
            return self.respond(400, {"error": str(exc)})
        with self.server.lock:
            try:
                response = self.server.api(data)
            except (OSError, ValueError, TypeError, ImportError) as exc:
                ctl = self.server.control
                ctl.disarm()
                if isinstance(exc, (OSError, ImportError)):
                    ctl.disconnect()
                return self.respond(400, dict(error=str(exc), port=ctl.port, armed=False))
        self.respond(200, response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=str.upper, help="FTDI port override such as COM3")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--check-board", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        import unittest
        tests = unittest.defaultTestLoader.discover(str(ROOT), pattern="test_controller.py")
        return 0 if tests.countTestCases() and unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful() else 1
    if args.check_board:
        ctl = Controller()
        try:
            ctl.connect(args.port)
            print("PASS - six test packets matched on", ctl.port)
        finally:
            ctl.disconnect()
        return 0
    with Pad(args.port) as app:
        print("Gesture controller | Keep this window open. Ctrl+C closes the server.")
        print("If the browser does not open, paste this local address into Chrome or Edge.")
        print(app.url, flush=True)
        if not args.no_browser:
            webbrowser.open(app.url)
        try:
            app.serve_forever(poll_interval=0.5)
        except KeyboardInterrupt:
            pass
        finally:
            with app.lock:
                app.control.disconnect()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
