"""Three gesture prototypes. FPGA distance classifier, preview and hold/release gate."""
from functools import reduce
from operator import xor
import struct
import time

POSES = ("Open palm", "Fist", "Peace sign")
ACTIONS = ("Play / pause", "Previous track", "Next track")
MEDIA_KEYS = (0xB3, 0xB1, 0xB0)
HOLD, RELEASE, MAX_GAP = 0.60, 0.45, 0.38
BIT_HINT = "Program basys3_gestures.bit, tap Up, then reconnect."


def vector(row):
    if type(row) is not list or len(row) != 64 or any(
            type(v) is not int or not 0 <= v <= 127 for v in row):
        raise ValueError("Expected an 8 by 8 silhouette with values from 0 to 127.")
    return row


def distance(a, b):
    return sum((x-y)**2 for x, y in zip(a, b, strict=True))


def reference(x, templates):
    d = [distance(x, t) for t in templates]
    return d.index(min(d)), d


def packet(x, templates):
    if len(templates) != 3:
        raise ValueError("Teach all three poses first.")
    data = b"\xb3" + b"".join(bytes(vector(v)) for v in (x, *templates))
    return data + bytes([reduce(xor, data)])


def classify(exchange, x, templates):
    reply = exchange(packet(x, templates), 15)
    if len(reply) != 15 or reply[0] != 0x53 or reduce(xor, reply):
        raise OSError("Missing or invalid FPGA reply. " + BIT_HINT)
    winner = reply[1]
    distances = list(struct.unpack_from("<3I", reply, 2))
    if max(distances) > 64*127**2 or winner != distances.index(min(distances)):
        raise OSError("Inconsistent FPGA scores. " + BIT_HINT)
    return winner, distances


def verify(exchange):
    """A local link check before the first live frame. Include ties and extremes."""
    images = [[0]*64, [127]*64, [i*37 % 128 for i in range(64)]]
    for test in images + [[63]*64, [127 if i % 2 else 0 for i in range(64)]]:
        if classify(exchange, test, images) != reference(test, images):
            raise OSError("FPGA self-check failed. " + BIT_HINT)
    ties = [images[0], images[0], images[1]]
    if classify(exchange, images[0], ties) != (0, [0, 0, 64*127**2]):
        raise OSError("FPGA tie check failed. " + BIT_HINT)


def send_media(action):
    """Emit only one of the three fixed Windows consumer keys on explicit opt-in."""
    import ctypes as c
    from ctypes import wintypes as w
    if type(action) is not int or not 0 <= action < 3:
        raise ValueError("Unsupported action.")

    class Keyboard(c.Structure):
        _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                    ("time", w.DWORD), ("extra", c.c_size_t)]

    class Mouse(c.Structure):
        _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD),
                    ("flags", w.DWORD), ("time", w.DWORD), ("extra", c.c_size_t)]

    class Event(c.Union):
        _fields_ = [("kb", Keyboard), ("mouse", Mouse)]

    class Input(c.Structure):
        _fields_ = [("kind", w.DWORD), ("event", Event)]

    fn = c.WinDLL("user32", use_last_error=True).SendInput
    fn.argtypes = (w.UINT, c.POINTER(Input), c.c_int)
    fn.restype = w.UINT
    events = (Input * 2)()
    for i, flags in enumerate((1, 3)):  # extended key, followed by key-up
        events[i].kind = 1
        events[i].event.kb = Keyboard(MEDIA_KEYS[action], 0, flags, 0, 0)
    if fn(2, events, c.sizeof(Input)) != 2:
        raise OSError("Windows did not accept the media key. Controls are off.")


class Gate:
    """Require a clear frame before each new action and discard stale holds."""
    def __init__(self):
        self.locked = True
        self.last = self.start = self.candidate = None
        self.count = 0

    def step(self, signal, now):
        if self.last is not None and now - self.last > MAX_GAP:
            self.__init__()
        self.last = now
        if signal != self.candidate:
            self.start = now
            self.candidate = signal
            self.count = 0
        self.count += 1
        if self.locked:
            if signal == "empty" and self.count >= 3 and now-self.start >= RELEASE:
                self.locked = False
            else:
                return "release", 0, False
        if signal == "empty":
            return "ready", 0, False
        if signal == "adjust" or signal == "unknown":
            return signal, 0, False
        progress = min(1, (now-self.start)/HOLD)
        if progress >= 1 and self.count >= 5:
            self.locked = True
            return "trigger", 1, True
        return "holding", progress, False


class Controller:
    def __init__(self, send=send_media):
        self.send = send
        self.templates = []
        self.link = self.exchange = self.port = None
        self.disarm()

    def disarm(self):
        self.armed = False
        self.gate = Gate()

    def disconnect(self):
        self.disarm()
        link, self.link = self.link, None
        self.exchange = self.port = None
        if link is not None:
            link.__exit__(None, None, None)

    def connect(self, port=None):
        from windows_uart import board_ports, session
        self.disconnect()
        ports = board_ports()
        if not port and len(ports) != 1:
            raise ValueError("Connect one Basys 3 and close other serial apps. Found " +
                             (", ".join(ports) or "no FTDI channel B port") + ".")
        port = port or ports[0]
        if port not in ports:
            raise ValueError("Expected a connected FTDI channel B port.")
        link = session(port)
        exchange = link.__enter__()
        try:
            verify(exchange)
        except Exception:
            link.__exit__(None, None, None)
            raise
        self.link, self.exchange, self.port = link, exchange, port

    def teach(self, rows):
        self.disarm()
        self.templates = []
        if type(rows) is not list or len(rows) != 3:
            raise ValueError("Teach three poses.")
        for i, row in enumerate(rows):
            vector(row)
            if sum(row) < 127*3:
                raise ValueError(f"{POSES[i]} has too little visible foreground.")
            for j in range(i):
                if distance(row, rows[j]) < 64*14**2:
                    raise ValueError(f"{POSES[i]} and {POSES[j].lower()} look too similar. "
                                     "Spread your fingers wider and teach again.")
        self.templates = rows

    def arm(self):
        self.disarm()
        if self.exchange is None or not self.templates:
            raise ValueError("Connect the FPGA and finish teaching before enabling keys.")
        self.armed = True

    def frame(self, state, x=None, clock=time.monotonic):
        if not self.templates:
            raise ValueError("Complete calibration first.")
        if state not in ("ok", "adjust", "empty"):
            raise ValueError("Unknown frame type.")
        winner = elapsed = scores = None
        if state == "ok":
            x = vector(x)
            if self.exchange is not None:
                t = time.monotonic()
                winner, scores = classify(self.exchange, x, self.templates)
                elapsed = round(1000*(time.monotonic()-t), 2)
            else:
                winner, scores = reference(x, self.templates)
            # Raw FPGA class is always the closest. Suppress ambiguous/outlying poses.
            best, second, _ = sorted(scores)
            if best > 64*30**2 or best*100 >= second*72 or sum(x) < 127*3:
                state = "unknown"
            else:
                state = winner
        status, progress, fire = self.gate.step(state, clock())
        if fire and self.armed:
            if self.exchange is None:
                raise ValueError("Hardware disconnected.")
            self.send(winner)
        return dict(status=status, progress=round(progress, 3), winner=winner,
                    scores=scores, elapsed=elapsed,
                    action=ACTIONS[winner] if fire else None, sent=fire and self.armed)
