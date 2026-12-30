"""Offline checks of the benchmark and wire format. No board is opened."""

from contextlib import redirect_stdout
from functools import reduce
from io import StringIO
import csv
import operator
import struct
import unittest
from unittest.mock import mock_open, patch

import benchmark as host


def emulate(sent, length):
    """Independent byte decoder, matrix multiplication and tile encoder."""
    n = {0xA4: 4, 0xA8: 8}[sent[0]]
    if len(sent) != 2*n*n + 2 or reduce(operator.xor, sent[1:]):
        raise AssertionError("Malformed request")
    data = struct.unpack(f"{2*n*n}b", sent[1:-1])
    a, b = data[:n*n], data[n*n:]
    payload = bytearray()
    for tile in range(n*n // 16):
        for pos in range(16):
            r = (tile // (n // 4))*4 + pos // 4
            c = (tile % (n // 4))*4 + pos % 4
            dot = sum(a[r*n+k] * b[k*n+c] for k in range(n))
            payload.extend(dot.to_bytes(4, "little", signed=True))
    if length != len(payload) + 2:
        raise AssertionError("Wrong reply length")
    return bytes([0x50 | n]) + payload + bytes([reduce(operator.xor, payload)])


class BenchmarkTests(unittest.TestCase):
    def test_wire_and_results(self):
        cases = [*host.sanity_cases(), *host.demo_cases()]
        for a, b in cases:
            n = len(a)
            sent = host.request(a, b)
            expected = bytes(x & 255 for mat in (a, b) for row in mat for x in row)
            self.assertEqual(sent[1:-1], expected)
            reply = emulate(sent, 4*n*n + 2)
            self.assertEqual(host.unpack_reply(sent, reply), host.reference(a, b))
        self.assertEqual(host.reference(*cases[1])[0][:2], [131072, -130048])
        self.assertEqual(host.reference(*cases[3])[0], [24, 38, 5, 4])
        self.assertEqual(host.reference(*cases[4])[-1][-1], 3047)

    def test_malformed_frames_and_values(self):
        a, b = next(host.demo_cases())
        sent = host.request(a, b)
        good = emulate(sent, 66)
        for bad in (b"", sent, good[:-1], b"\x5A" + good[1:],
                    good[:-1] + bytes([good[-1] ^ 1])):
            with self.assertRaises(ValueError):
                host.unpack_reply(sent, bad)
        with self.assertRaises(ValueError):
            host.request(a, b[:-1])
        a[0][0] = -129
        with self.assertRaises(ValueError):
            host.request(a, b)

    def test_controlled_timings(self):
        # One slow warm-up and five unsorted samples for each size.
        ticks = []
        for i, ms in enumerate([5, 6, 7, 750, 2, 9, 1, 5, 3, 750, 4, 8, 6, 41, 5]):
            ticks.extend([i, i + ms / 1000])
        with patch.object(host, "perf_counter", side_effect=ticks) as clock, redirect_stdout(StringIO()):
            rows = host.run(emulate)
        self.assertEqual(clock.call_count, 30)
        self.assertEqual([row["step17_median_ms"] for row in rows], [10.0136, 35.934])
        self.assertEqual([row["new_median_ms"] for row in rows], [3, 6])
        for row, samples in zip(rows, [[2, 9, 1, 5, 3], [4, 8, 6, 41, 5]]):
            self.assertEqual(row["step17_baud"], 115200)
            self.assertEqual(row["step18_baud"], 1000000)
            self.assertAlmostEqual(row["speedup_vs_step17"],
                                   row["step17_median_ms"] / row["new_median_ms"], places=6)
            self.assertEqual([row[f"trial_{i}_ms"] for i in range(1, 6)], samples)
        fake = mock_open()
        with patch.object(host.Path, "open", fake):
            path = host.save_results(rows)
        self.assertRegex(path.name, r"^grid1m_\d{8}_\d{6}_\d{6}\.csv$")
        fake.assert_called_once_with("x", newline="", encoding="utf-8")
        saved = "".join(call.args[0] for call in fake().write.call_args_list)
        self.assertEqual(list(csv.DictReader(StringIO(saved))),
                         [{k: str(v) for k, v in row.items()} for row in rows])

    def test_wrong_bitstream_hint(self):
        a, b = next(host.demo_cases())
        sent = host.request(a, b)
        for reply in (b"", sent, b"\x54", b"\x01"):
            with self.assertRaisesRegex(ValueError, "basys3_grid_1m.bit"):
                host.unpack_reply(sent, reply)

    def test_wrong_result(self):
        def wrong(sent, length):
            return b"\x54" + bytes(length - 1)  # Valid checksum, incorrect product.
        with self.assertRaisesRegex(ValueError, "Python expected"):
            host.run(wrong)


if __name__ == "__main__":
    unittest.main()
