"""Run with python -B -m unittest -v test_digits. No port is opened."""
import contextlib
import io
import unittest

from digits import check_trace, evaluate, infer, load_data, simulate
from draw_ui import normalize_strokes
from protocol import checksum


class DigitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.samples = load_data()

    def test_whole_split(self):
        labels = [s["label"] for s in self.samples]
        self.assertEqual([labels.count(i) for i in range(10)], [36]*10)
        with contextlib.redirect_stdout(io.StringIO()):
            hits = evaluate(self.model, self.samples, simulate, "sim", output_dir=None)
        self.assertEqual(hits, self.model["int_correct"])

    def test_one_image_and_last_two_columns(self):
        s = self.samples[0]
        scores, trace, _ = infer([s["pixels"]], self.model, simulate)
        check_trace(trace)
        self.assertEqual(scores, [s["scores"]])
        self.assertTrue(all(row == [0]*8 for row in trace[0][0][1:]))
        self.assertTrue(all(row[2:] == [0]*6 for _, b, _ in trace[-4:] for row in b))

    def test_fails_closed_on_invalid_packet(self):
        def bad(packet, length):
            response = bytearray(simulate(packet, length))
            response[2] ^= 1
            return bytes(response)
        with self.assertRaisesRegex(ValueError, "checksum"):
            infer([self.samples[1]["pixels"]], self.model, bad)
        with self.assertRaisesRegex(ValueError, "No reply"):
            infer([self.samples[1]["pixels"]], self.model, lambda *args: b"")

    def test_wrong_arithmetic_even_with_valid_checksum(self):
        def bad(packet, length):
            response = bytearray(simulate(packet, length))
            response[1] ^= 1
            response[-1] = checksum(response[1:-1])
            return bytes(response)
        _, trace, _ = infer([self.samples[1]["pixels"]], self.model, bad)
        with self.assertRaisesRegex(ValueError, "Product 1, row 0, column 0"):
            check_trace(trace)

    def test_empty_and_invalid_inputs(self):
        for pixels in ([], [[1]*63], [[-1]*64], [[17]*64], [[0]*64]*9):
            with self.assertRaises(ValueError):
                infer(pixels, self.model, simulate)

    def test_handwriting_grid(self):
        self.assertEqual(normalize_strokes([]), [0]*64)
        a = normalize_strokes([[(1, 1), (4, 1), (2, 6)]])
        b = normalize_strokes([[(30, 30), (90, 30), (50, 130)]])
        self.assertEqual(a, b)
        self.assertTrue(0 < max(a) <= 16 and min(a) == 0 and len(a) == 64)
        rows, trace, _ = infer([a], self.model, simulate)
        check_trace(trace)
        self.assertEqual(len(rows[0]), 10)


if __name__ == "__main__":
    unittest.main()
