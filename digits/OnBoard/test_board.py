"""Offline tests only. No hardware, port discovery or GUI required."""
from collections import Counter
import contextlib
import csv
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import board


def checksum(data):
    result = 0
    for byte in data:
        result ^= byte
    return bytes([result])


class FakeBoard:
    """Independently evaluate the integer model and serialize its outputs."""
    formats = {0xD1: (1, 0x71, 5), 0xD4: (4, 0x74, 8),
               0xE1: (1, 0x61, 45), 0xE4: (4, 0x64, 168)}

    def __init__(self):
        self.net = json.loads((board.ROOT / "augmented.json").read_text(encoding="utf-8"))
        self.calls = Counter()

    def classify(self, pixels):
        def layer(inputs, weights, biases):
            values = biases.copy()
            for x, row in zip(inputs, weights, strict=True):
                for j, w in enumerate(row):
                    values[j] += x * w
            return values

        m = self.net
        d = m["divisor"]
        z = layer(pixels, m["w1"], m["b1"])
        hidden = [min(127, max(0, (x + d // 2) // d)) for x in z]
        return layer(hidden, m["w2"], m["b2"])

    def exchange(self, sent, size):
        n, header, length = self.formats[sent[0]]
        if (size != length or len(sent) != 64 * n + 2 or max(sent[1:-1]) > 16
                or checksum(sent[:-1]) != sent[-1:]):
            raise AssertionError("Incorrect request or reply length")
        self.calls[sent[0]] += 1
        rows = [self.classify(sent[i:i + 64]) for i in range(1, len(sent) - 1, 64)]
        result = bytes([header, 0xAB, 0x03]) + bytes(row.index(max(row)) for row in rows)
        if length > 8:
            result += b"".join(x.to_bytes(4, "little", signed=True) for row in rows for x in row)
        return result + checksum(result)


class HostTests(unittest.TestCase):
    def test_full_run(self):
        samples, expected = board.reference()
        fake = FakeBoard()
        with TemporaryDirectory() as tmp, patch.object(board, "ROOT", Path(tmp)):
            log = io.StringIO()
            with contextlib.redirect_stdout(log):
                self.assertTrue(board.check_modes(fake.exchange, samples, expected))
                board.measure(fake.exchange, samples, expected)
            self.assertIn("354/360", log.getvalue())
            with next(Path(tmp).glob("board_*.csv")).open(newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 360)
            for row in rows:
                self.assertEqual(int(row["batch_cycles"]), 0x03AB)
                scores = tuple(int(row[f"score_{k}"]) for k in range(10))
                self.assertEqual(scores, expected[int(row["index"])])
        self.assertEqual(fake.calls, {0xE1: 1, 0xD1: 16, 0xE4: 90, 0xD4: 1})

    def test_display_uses_returned_digit(self):
        def exchange(sent, size):
            self.assertEqual((sent[0], size), (0xE1, 45))
            # Deliberately return digit 7 despite a larger score at position 1.
            data = bytes([0x61, 1, 0, 7]) + bytes.fromhex("00000080 ffffff7f") + bytes(32)
            return data + checksum(data)
        digit, scores = board.drawing(exchange, [16] * 64)
        self.assertEqual(digit, 7)
        self.assertEqual(scores[:2], (-2**31, 2**31 - 1))

    def test_invalid_inputs(self):
        image = [0] * 64
        invalid = [[], [image, image], [image[:-1]], [image + [0]]]
        invalid.extend([[value] + image[1:]] for value in (-1, 17, 0.0, True))
        for images in invalid:
            with self.assertRaises(ValueError):
                board.infer(self.fail, images)

    def test_reject_bad_replies(self):
        errors = [b"", b"abc", bytes([0x71, 1, 0, 2, 0])]
        # Wrong header, out-of-range digit, zero cycles, all with good checksums.
        for values in ([0x61, 1, 0, 2], [0x71, 1, 0, 10], [0x71, 0, 0, 1]):
            errors.append(bytes(values) + checksum(values))
        for raw in errors:
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "basys3_digits.bit"):
                board.infer(lambda sent, size: raw, [[0] * 64])

    def test_cli_without_devices(self):
        fake = FakeBoard()
        opened = []

        def session(port):
            opened.append(port)
            return contextlib.nullcontext(fake.exchange)

        def run(predict, examples, mode):
            self.assertEqual(mode, "Basys 3 / COM3")
            digit, scores = predict([8] * 64)
            self.assertIn(digit, range(10))
            self.assertEqual(len(scores), 10)

        uart = SimpleNamespace(board_ports=lambda: ["COM3", "COM4"], session=session, BAUD=1_000_000)
        with patch.dict(sys.modules, windows_uart=uart, draw_ui=SimpleNamespace(run=run)), \
                patch.object(sys, "platform", "win32"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(board.main(["--list"]), 0)
            with self.assertRaisesRegex(ValueError, "select a port"):
                board.main([])
            self.assertEqual(opened, [])
            self.assertEqual(board.main(["--draw", "--port", "com3"]), 0)
        self.assertEqual(opened, ["COM3"])
        self.assertEqual(fake.calls, {0xE1: 1})

    def test_detect_score_mismatch(self):
        samples, expected = board.reference()
        fake = FakeBoard()
        expected[samples[3]["index"]] = (0,) * 10
        with TemporaryDirectory() as tmp, patch.object(board, "ROOT", Path(tmp)):
            with self.assertRaisesRegex(ValueError, "differ"), contextlib.redirect_stdout(io.StringIO()):
                board.measure(fake.exchange, samples[:4], expected)

    def test_replay(self):
        fake = FakeBoard()
        with TemporaryDirectory() as tmp, patch.object(board, "ROOT", Path(tmp) / "OnBoard"):
            board.ROOT.mkdir()
            with self.assertRaisesRegex(ValueError, "No saved round"):
                board.replay_path("")
            folder = Path(tmp) / "Handwriting"
            folder.mkdir()
            (folder / "handwriting_1.json").touch()
            latest = folder / "handwriting_2.json"
            rows = [{"label": n, "pixels": [n + 1] * 64, "prediction": -1} for n in range(10)]
            latest.write_text(json.dumps({"samples": rows}), encoding="utf-8")
            self.assertEqual(board.replay_path(""), latest)
            with contextlib.redirect_stdout(io.StringIO()):
                board.measure(fake.exchange, board.load_samples(latest, replay=True))
            self.assertEqual(fake.calls, {0xE1: 10})
            self.assertTrue(list(board.ROOT.glob("replay_*.csv")))


if __name__ == "__main__":
    unittest.main()
