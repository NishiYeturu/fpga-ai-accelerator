"""Offline host checks. No webcam, browser, serial device or media key is used."""

from contextlib import contextmanager
import ctypes
import http.client
import json
from random import Random
import struct
import sys
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app
import controller as ctl


def poses():
    return [[level] * 64 for level in (16, 64, 112)]


def checksum(payload):
    result = 0
    for byte in payload:
        result ^= byte
    return result


def answer(label, scores, header=0x53):
    payload = struct.pack("<BBIII", header, label, *scores)
    return payload + bytes([checksum(payload)])


def mesh(payload, size):
    """Decode the wire request and use the RTL's 4 x 4 Gram matrix identity.

    Deliberately independent of controller.reference's per-pixel subtraction.
    """
    if (len(payload) != 258 or size != 15 or payload[0] != 0xB3
            or checksum(payload) or max(payload[1:-1]) > 127):
        raise AssertionError("Malformed gesture request")
    rows = [payload[i:i+64] for i in range(1, 257, 64)]
    gram = [[sum(a*b for a, b in zip(x, y)) for y in rows] for x in rows]
    scores = [gram[0][0] + gram[t][t] - 2 * gram[0][t] for t in (1, 2, 3)]
    return answer(min(range(3), key=scores.__getitem__), scores)


class FakeUART:
    def __init__(self):
        self.ports = ["COM82"]
        self.active = False
        self.exchange = Mock(side_effect=mesh)

    def board_ports(self):
        return self.ports

    @contextmanager
    def session(self, port):
        if self.active or port not in self.ports:
            raise AssertionError("Invalid port or unreleased link")
        self.active = True
        try:
            yield self.exchange
        finally:
            self.active = False


class WireTests(unittest.TestCase):
    def test_reference_vs_gram_matrix(self):
        exchange = Mock(side_effect=mesh)
        ctl.verify(exchange)
        self.assertEqual(exchange.call_count, 6)
        rng = Random(112)
        for _ in range(64):
            image, *samples = [[rng.randrange(128) for _ in range(64)] for _ in range(4)]
            self.assertEqual(ctl.classify(mesh, image, samples), ctl.reference(image, samples))
        samples = [[0]*64, [127]*64, [127]*64]
        self.assertEqual(ctl.classify(mesh, samples[1], samples), (1, [1032256, 0, 0]))

    def test_serialization_and_invalid_inputs(self):
        image = list(range(64))
        self.assertEqual(ctl.packet(image, poses())[1:-1], bytes(image + sum(poses(), [])))
        for row in ([0]*63, [0]*65, [True]*64, [0.0]*64, [-1]*64, [128]*64, None):
            with self.assertRaises(ValueError):
                ctl.packet(row, poses())
        with self.assertRaises(ValueError):
            ctl.packet(image, poses()[:2])

    def test_serial_rejects_invalid_scores_header_checksum_and_length(self):
        good = answer(0, [0, 1, 2])
        for bad in (b"", good[:-1], good + b"0", good[:-1] + b"\0",
                    answer(0, [1, 2, 3], 0x54), answer(1, [0, 0, 2]),
                    answer(2, [0, 1, 2]), answer(0, [0, 1, 1032257])):
            with self.assertRaises(OSError):
                ctl.classify(Mock(return_value=bad), poses()[0], poses())

    def test_media_key_allowlist_mock_only(self):
        # Stub the native boundary so the test cannot inject a real key.
        send = Mock(return_value=2)
        with patch.object(ctypes, "WinDLL", create=True,
                          return_value=SimpleNamespace(SendInput=send)):
            for label, key in enumerate((0xB3, 0xB1, 0xB0)):
                ctl.send_media(label)
                n, pair, width = send.call_args.args
                self.assertEqual((n, width), (2, ctypes.sizeof(pair[0])))
                self.assertEqual([(e.kind, e.event.kb.vk, e.event.kb.flags) for e in pair],
                                 [(1, key, 1), (1, key, 3)])
            for invalid in (True, -1, 3, "0"):
                with self.assertRaises(ValueError):
                    ctl.send_media(invalid)
            self.assertEqual(send.call_count, 3)
            send.return_value = 0
            with self.assertRaises(OSError):
                ctl.send_media(0)


class MockLinkTests(unittest.TestCase):
    def setUp(self):
        self.uart = FakeUART()
        stub = patch.dict(sys.modules, {"windows_uart": self.uart})
        stub.start()
        self.addCleanup(stub.stop)
        self.sender = Mock()
        self.pad = ctl.Controller(send=self.sender)
        self.addCleanup(self.pad.disconnect)
        self.now = 0

    def frames(self, signal, count=9, interval=0.12):
        rows = []
        for _ in range(count):
            self.now += interval
            if isinstance(signal, str):
                rows.append(self.pad.frame(signal, clock=lambda: self.now))
            else:
                rows.append(self.pad.frame("ok", signal, clock=lambda: self.now))
        return rows


class ControllerTests(MockLinkTests):
    def test_port_choice_and_bad_self_check_close_link(self):
        for ports in ([], ["COM82", "COM83"]):
            self.uart.ports = ports
            with self.assertRaises(ValueError):
                self.pad.connect()
        with self.assertRaises(ValueError):
            self.pad.connect("COM1")
        self.uart.exchange.side_effect = None
        self.uart.exchange.return_value = answer(0, [0, 1, 2])
        with self.assertRaises(OSError):
            self.pad.connect("COM82")
        self.assertFalse(self.uart.active)
        self.assertIsNone(self.pad.exchange)

    def test_preview_requires_opt_in_and_hardware(self):
        self.pad.teach(poses())
        with self.assertRaises(ValueError):
            self.pad.arm()
        for connected in (False, True):
            if connected:
                self.pad.connect()
            self.frames("empty")
            events = self.frames(poses()[0])
            self.assertEqual([r["action"] for r in events if r["action"]], ["Play / pause"])
            self.assertFalse(any(r["sent"] for r in events))
        self.sender.assert_not_called()

    def test_only_one_action_per_hold_and_release_required(self):
        self.pad.teach(poses())
        self.pad.connect()
        self.pad.arm()
        self.frames(poses()[0])
        self.frames("adjust")
        self.frames("empty", 3)  # too short
        self.frames(poses()[1])
        self.sender.assert_not_called()
        for label in (2, 1, 0):
            self.assertEqual(self.frames("empty")[-1]["status"], "ready")
            events = self.frames(poses()[label], 25)
            self.assertEqual([e["action"] for e in events if e["sent"]], [ctl.ACTIONS[label]])
            self.frames(poses()[(label+1) % 3])
            self.sender.assert_called_with(label)
        self.assertEqual(self.sender.call_count, 3)
        self.pad.disconnect()
        self.assertFalse(self.pad.armed)
        self.assertFalse(self.uart.active)

    def test_ambiguity_interrupts_hold_and_gap_locks(self):
        self.pad.connect()
        self.pad.teach(poses())
        self.pad.arm()
        self.frames("empty")
        for ambiguous in [[40]*64, [39]*64, [0]*64, [0, 127]*32]:
            self.frames(poses()[0], 4)
            self.assertEqual(self.frames(ambiguous)[-1]["status"], "unknown")
        self.frames(poses()[1], 4)
        self.frames(poses()[2], 4)
        self.now += ctl.MAX_GAP + 0.1
        self.assertEqual(self.frames(poses()[2])[-1]["status"], "release")
        self.sender.assert_not_called()
        self.frames("empty")
        self.frames(poses()[2])
        self.sender.assert_called_once_with(2)

    def test_minimum_frame_count_and_reteach(self):
        self.pad.connect()
        self.pad.teach(poses())
        self.pad.arm()
        self.frames("empty")
        self.frames(poses()[1], 4, 0.25)  # long enough but under five frames
        self.sender.assert_not_called()
        for rows in [[], [[0]*64] + poses()[1:], [poses()[0]]*3]:
            with self.assertRaises(ValueError):
                self.pad.teach(rows)
            self.assertFalse(self.pad.armed)
            with self.assertRaises(ValueError):
                self.pad.arm()


class LocalPageTests(MockLinkTests):
    def setUp(self):
        super().setUp()
        self.server = app.Pad()
        self.server.control = self.pad
        self.addCleanup(self.server.server_close)
        worker = Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(worker.join, 1)
        self.addCleanup(self.server.shutdown)

    def request(self, data=None, code=200, path="/api", **overrides):
        headers = {"Origin": self.server.origin, "Content-Type": "application/json",
                   "X-Pad": self.server.token, **overrides}
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            body = None if data is None else json.dumps(data)
            conn.request("GET" if data is None else "POST", path, body, headers)
            response = conn.getresponse()
            content = response.read()
            self.assertEqual(response.status, code, content[:250])
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            if data is None:
                return content
            return json.loads(content)
        finally:
            conn.close()

    def test_local_page_and_api(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertIn(b"GestureVision", self.request(path="/vision.js"))
        self.request(path="/controller.py", code=404)
        for headers in ({"Origin": "https://example.invalid"}, {"X-Pad": "bad"},
                        {"Host": "example.invalid"}, {"Content-Type": "text/plain"}):
            self.request({"op":"connect"}, 403, **headers)
        self.assertFalse(self.uart.active)
        self.request(["wrong shape"], 400)
        self.request({"op":"status", "large":"a"*4096}, 400)
        self.assertFalse(self.request({"op":"teach", "templates":poses()})["armed"])
        self.request({"op":"arm"}, 400)
        self.assertEqual(self.request({"op":"connect"})["port"], "COM82")
        self.assertTrue(self.request({"op":"arm"})["armed"])
        result = self.request({"op":"frame", "state":"ok", "x":poses()[1]})
        self.assertEqual(result["winner"], 1)
        self.assertFalse(result["sent"])
        self.request({"op":"frame", "state":"ok", "x":[127]}, 400)
        self.assertFalse(self.request({"op":"status"})["armed"])
        self.request({"op":"arm"})
        self.uart.exchange.side_effect = OSError("Simulated disconnect")
        error = self.request({"op":"frame", "state":"ok", "x":poses()[1]}, 400)
        self.assertFalse(error["armed"])
        self.assertIsNone(error["port"])
        self.assertFalse(self.uart.active)
        self.sender.assert_not_called()

    def test_idle_disarm_and_disconnect(self):
        self.request({"op":"connect"})
        self.request({"op":"teach", "templates":poses()})
        self.request({"op":"arm"})
        with self.server.lock:
            self.server.last_contact -= 3
        self.server.service_actions()
        self.assertFalse(self.pad.armed)
        self.assertTrue(self.uart.active)
        with self.server.lock:
            self.server.last_contact -= 31
        self.server.service_actions()
        self.assertFalse(self.uart.active)
        self.sender.assert_not_called()


if __name__ == "__main__":
    unittest.main()
