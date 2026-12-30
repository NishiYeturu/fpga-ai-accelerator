"""Offline checks for the ten-image round. No serial port or window is used."""
import unittest

import blind
import digits
from protocol import checksum


class RoundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.samples = digits.load_data()

    def setUp(self):
        self.images = [s["pixels"].copy() for s in self.samples[:10]]

    def test_scores_order_and_padding(self):
        packets = []

        def exchange(packet, length):
            packets.append(packet)
            return digits.simulate(packet, length)

        rows = blind.score_round(self.images, self.model, exchange)
        self.assertEqual(rows, [s["scores"] for s in self.samples[:10]])
        self.assertTrue(all(type(score) is int for row in rows for score in row))
        self.assertEqual(len(packets), 80)
        # The first layer uses 32 requests. The last six input rows in
        # the second batch must be zero for every tile of that layer.
        for packet in packets[40:72]:
            self.assertEqual(packet[1 + 2*8:1 + 8*8], bytes(6*8))

    def test_invalid_round_stops_before_exchange(self):
        def unexpected_exchange(packet, length):
            self.fail("An invalid round must not start inference.")

        cases = {
            "nine": self.images[:-1],
            "eleven": self.images + self.images[:1],
            "blank": self.images[:-1] + [[0]*64],
            "short": self.images[:-1] + [[1]*63],
            "negative": self.images[:-1] + [[-1]*64],
            "too bright": self.images[:-1] + [[17]*64],
            "fractional": self.images[:-1] + [[1.5]*64],
        }
        for name, images in cases.items():
            with self.subTest(case=name), self.assertRaises(ValueError):
                blind.score_round(images, self.model, unexpected_exchange)

    def test_bad_checksum(self):
        def damaged(packet, length):
            reply = bytearray(digits.simulate(packet, length))
            reply[-1] ^= 1
            return bytes(reply)

        with self.assertRaisesRegex(ValueError, "checksum"):
            blind.score_round(self.images, self.model, damaged)

    def test_wrong_product_with_valid_checksum_in_either_batch(self):
        for fault_at in (40, 80):
            count = 0

            def wrong_product(packet, length):
                nonlocal count
                count += 1
                reply = bytearray(digits.simulate(packet, length))
                if count == fault_at:
                    # The last word is padding and cannot change a returned score.
                    reply[-5] ^= 1
                    reply[-1] = checksum(reply[1:-1])
                return bytes(reply)

            with self.subTest(exchange=fault_at), self.assertRaisesRegex(
                    ValueError, "Product 40, row 7, column 7"):
                blind.score_round(self.images, self.model, wrong_product)


if __name__ == "__main__":
    unittest.main()
