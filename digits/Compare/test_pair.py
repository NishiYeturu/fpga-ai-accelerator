"""All tests here run in software. No port is opened."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from blind import grade
from digits import load_data, simulate
from draw_ui import normalize_strokes
from pair import ROOT, run_pair, save_pair, load_round
import pen_probe


class ComparisonTests(unittest.TestCase):
    def test_held_out_predictions(self):
        _, samples = load_data()
        expected = json.loads((ROOT / "expected.json").read_text(encoding="utf-8"))
        self.assertEqual(expected["indices"], [r["index"] for r in samples])
        totals = [0, 0]
        mistakes = [set(), set()]
        for i in range(0, 360, 10):
            part = samples[i:i+10]
            a, b = run_pair([r["pixels"] for r in part], simulate)
            self.assertEqual(a, [s["scores"] for s in part])
            self.assertEqual(b, expected["scores"][i:i+10])
            for j, rows in enumerate([a, b]):
                for s, row in zip(part, rows):
                    if max(range(10), key=row.__getitem__) == s["label"]:
                        totals[j] += 1
                    else:
                        mistakes[j].add(s["index"])
        print("Held-out totals out of 360:", totals, "Shared misses:", len(mistakes[0] & mistakes[1]))
        self.assertEqual(totals, [354, 354])

    def test_synthetic_strokes(self):
        # A separate shape generator with no calls to the training generator.
        samples = list(pen_probe.samples())
        hits = [0, 0]
        for i in range(0, len(samples), 10):
            batch = samples[i:i+10]
            images = [normalize_strokes(paths) for paths, _ in batch]
            for j, rows in enumerate(run_pair(images, simulate)):
                hits[j] += sum(max(range(10), key=row.__getitem__) == y
                               for row, (_, y) in zip(rows, batch))
        print("Synthetic totals out of 200:", hits)
        self.assertEqual(hits, [157, 199])

    def test_pair_replay(self):
        _, samples = load_data()
        order = list(reversed(range(10)))
        inputs = [next(r["pixels"] for r in samples if r["label"] == d) for d in order]
        packet_log = []
        def exchange(packet, length):
            packet_log.append(packet)
            return simulate(packet, length)
        a, b = run_pair(inputs, exchange)
        self.assertEqual(len(packet_log), 160)
        for offset in (0, 40):
            for i in range(32):
                k = offset+i
                self.assertEqual(packet_log[k][1:65], packet_log[k+80][1:65])
        with TemporaryDirectory() as folder:
            path = save_pair(grade(order, inputs, a), grade(order, inputs, b),
                             "offline", Path(folder))
            targets, pixels, _ = load_round(path)
            self.assertEqual((order, inputs), (targets, pixels))
            self.assertEqual((a, b), run_pair(pixels, simulate))
            path.write_text('{"samples":[]}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_round(path)


if __name__ == "__main__":
    unittest.main()
