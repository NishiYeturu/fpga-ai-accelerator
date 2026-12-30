"""Offline checks for the tile scheduler. No serial port is opened."""

import random
import struct
import unittest
from functools import reduce
from operator import xor
from unittest.mock import Mock

from tiles import tiled_matmul


def response(values):
    payload = struct.pack("<4i", *values)
    return b"\x5a" + payload + bytes([reduce(xor, payload)])


def emulate(request):
    """Decode an actual request and model one four-PE transaction."""
    if len(request) != 10 or request[0] != 0xA5 or reduce(xor, request[1:]) != 0:
        raise AssertionError("Invalid request frame")
    a, b, c, d, e, f, g, h = struct.unpack("8b", request[1:9])
    return response((a*e + b*g, a*f + b*h, c*e + d*g, c*f + d*h))


class TileTests(unittest.TestCase):
    def test_shapes_and_packet_counts(self):
        rng = random.Random(15)

        def matrix(rows, cols):
            return [[rng.randint(-128, 127) for _ in range(cols)] for _ in range(rows)]

        for m, k, n, count in [(4, 4, 4, 8), (8, 8, 8, 64), (3, 5, 7, 24),
                               (1, 3, 2, 2), (4, 1, 3, 4), (2, 2, 1, 1)]:
            with self.subTest(shape=(m, k, n)):
                a, b = matrix(m, k), matrix(k, n)
                expected = [[sum(x*y for x, y in zip(row, col)) for col in zip(*b)]
                            for row in a]
                exchange = Mock(side_effect=emulate)
                self.assertEqual(tiled_matmul(a, b, exchange), expected)
                self.assertEqual(exchange.call_count, count)

    def test_zero_padding_on_wire(self):
        exchange = Mock(side_effect=emulate)
        self.assertEqual(tiled_matmul([[-3]], [[5]], exchange), [[-15]])
        self.assertEqual(exchange.call_args.args[0][1:9], bytes([253, 0, 0, 0, 5, 0, 0, 0]))

    def test_wide_signed_sums(self):
        self.assertEqual(tiled_matmul([[-128]*4], [[-128, 127]]*4, emulate),
                         [[65536, -65024]])

    def test_adds_both_device_replies(self):
        # Deliberately disagree with the software product. Both replies must count.
        exchange = Mock(side_effect=[response((7, -2, 3, 9)), response((-3, 4, 1, -6))])
        product = tiled_matmul([[1, 2, 3, 4], [5, 6, 7, 8]], [[2, 3]]*4, exchange)
        self.assertEqual(product, [[4, 2], [4, 3]])
        self.assertEqual(exchange.call_count, 2)

    def test_bad_replies(self):
        good = response((1, 2, 3, 4))
        for bad in (b"", good[:-1], b"\x00" + good[1:], good[:-1] + bytes([good[-1] ^ 1])):
            with self.subTest(reply=bad), self.assertRaises(ValueError):
                tiled_matmul([[1]], [[1]], lambda packet: bad)

    def test_invalid_inputs_before_first_transfer(self):
        for a, b in [([], [[1]]), ([[1]], []), ([[]], [[]]), ([[1, 2]], [[1]]),
                     ([[1], [2, 3]], [[4]]), ([[1, 2]], [[3], [4, 5]]),
                     ([[1, 2, 128]], [[1]]*3), ([[2]], [[0, -129]]), ([[1.5]], [[1]])]:
            with self.subTest(a=a, b=b):
                exchange = Mock(side_effect=AssertionError("Sent invalid input"))
                with self.assertRaises(ValueError):
                    tiled_matmul(a, b, exchange)
                exchange.assert_not_called()


if __name__ == "__main__":
    unittest.main()
