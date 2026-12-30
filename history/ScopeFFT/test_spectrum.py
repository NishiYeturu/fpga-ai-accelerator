"""Exercise the host spectrum using deterministic samples and a direct DFT."""
import cmath
import csv
import math
from pathlib import Path
import random
import tempfile
import unittest

import acquisition as acq
from spectrum import analyze, save_spectrum, check_demos
from test_scope import simulate


WINDOWS = ("Rectangular", "Hann")


def reference_amplitudes(codes, window):
    """Compute every real-input bin by direct projection, without an FFT."""
    mean = sum(codes) / 512
    # sin² is the periodic Hann window. Its average gain is exactly 1/2.
    taps = ([math.sin(math.pi * i / 512)**2 for i in range(512)]
            if window == "Hann" else [1.0] * 512)
    volts = [(v - mean) * w / 4096 for v, w in zip(codes, taps)]
    scale = sum(taps)
    out = [0.0]
    for k in range(1, 257):
        projection = sum(v * cmath.exp(-1j * math.tau * k * i / 512)
                         for i, v in enumerate(volts))
        out.append(abs(projection) * (1 if k == 256 else 2) / scale)
    return out


class SpectrumTests(unittest.TestCase):
    def test_board_demos_are_measured(self):
        messages = []
        check_demos(simulate, "Mock", messages.append)
        self.assertEqual(len(messages), 2)
        self.assertIn("3004.808 Hz", messages[0])
        self.assertIn("0.12479 V", messages[1])

        def reduced_swing(req, length):
            # Change only the waveform amplitude and repair the packet checksum.
            from test_scope import reply
            import struct
            data = simulate(req, length)
            if req[0] != 0xC6:
                return data
            codes = struct.unpack_from("<512H", data, 8)
            return reply(data[:8]+struct.pack("<512H", *(1024+x//2 for x in codes)))

        with self.assertRaisesRegex(ValueError, "magnitude"):
            check_demos(reduced_swing, "Mock")

    def test_all_bins_against_independent_projection(self):
        rng = random.Random(20261229)
        codes = [rng.randrange(4096) for _ in range(512)]
        original = codes.copy()
        for window in WINDOWS:
            with self.subTest(window=window):
                result = analyze(codes, 48000.0, window)
                expected = reference_amplitudes(original, window)
                self.assertEqual(codes, original)
                self.assertEqual(len(result.amplitudes), 257)
                for k, value in enumerate(expected):
                    self.assertAlmostEqual(result.amplitudes[k], value, delta=1e-11,
                                           msg=f"Bin {k} in {window}")
                peak = max(range(1, 257), key=expected.__getitem__)
                self.assertEqual(result.peak_bin, peak)
                self.assertAlmostEqual(result.peak_hz, peak * 48000 / 512)
                self.assertAlmostEqual(result.peak_v, expected[peak], places=11)

    def test_dc_is_reported_separately(self):
        for code in (0, 2048, 4095):
            for window in WINDOWS:
                result = analyze((code,) * 512, 1000.0, window)
                self.assertEqual(result.mean_v, code / 4096)
                self.assertEqual(max(result.amplitudes), 0)
                self.assertIsNone(result.peak_bin)
                self.assertIsNone(result.peak_hz)
                self.assertEqual(result.peak_v, 0)

    def test_known_tone_amplitude_independent_of_bias_and_window(self):
        # A quarter-rate sine has exact integer samples. +1024 codes = 0.25 V peak.
        for bias in (1024, 2048, 3071):
            tone = [bias, bias + 1024, bias, bias - 1024] * 128
            for window in WINDOWS:
                result = analyze(tone, 128000.0, window)
                self.assertAlmostEqual(result.mean_v, bias / 4096)
                self.assertEqual(result.peak_bin, 128)
                self.assertEqual(result.peak_hz, 32000.0)
                self.assertAlmostEqual(result.peak_v, 0.25, places=11)
                side = 0.125 if window == "Hann" else 0
                self.assertAlmostEqual(result.amplitudes[127], side, places=11)
                self.assertAlmostEqual(result.amplitudes[129], side, places=11)
                self.assertAlmostEqual(result.amplitudes[1], 0, places=11)

    def test_nyquist_has_no_mirror_to_double(self):
        alternating = [1024, 3072] * 256
        result = analyze(alternating, 8000.0)
        self.assertEqual(result.peak_bin, 256)
        self.assertEqual(result.peak_hz, 4000.0)
        self.assertAlmostEqual(result.peak_v, 0.25)
        hann = analyze(alternating, 8000.0, "Hann")
        self.assertAlmostEqual(hann.amplitudes[256], 0.25)
        self.assertAlmostEqual(hann.amplitudes[255], 0.25)

    def test_hann_reduces_distant_leakage_for_an_off_bin_tone(self):
        codes = [round(1900 + 1500 * math.sin(math.tau * 37.25 * i / 512))
                 for i in range(512)]
        rect = analyze(codes, 51200.0)
        hann = analyze(codes, 51200.0, "Hann")
        self.assertEqual((rect.peak_hz, hann.peak_hz), (3700, 3700))
        # Exclude the main lobe. A nearby bin can grow even as distant leakage falls.
        def far_peak(result):
            return max(a for k, a in enumerate(result.amplitudes) if abs(k - 37) >= 5)
        self.assertLess(far_peak(hann), 0.1 * far_peak(rect))

    def test_triggered_demo_harmonics_and_rate_scaling(self):
        for source in range(1, 5):
            for rate_id, rate in enumerate(acq.RATES):
                with self.subTest(source=source, rate_id=rate_id):
                    cfg = acq.Trigger(level=2101, falling=bool(rate_id % 2))
                    rec = acq.collect(source, rate_id, simulate, "Mock", trigger=cfg)
                    self.assertTrue(rec.hit)
                    result = analyze(rec.codes, rec.rate)
                    self.assertEqual(result.peak_bin, 8)
                    self.assertAlmostEqual(result.bin_hz, rate / 512)
                    self.assertAlmostEqual(result.peak_hz, rate / 64)
                    amplitudes = result.amplitudes
                    # The finite 64-sample period makes these ratios approximate.
                    second = amplitudes[16] / amplitudes[8]
                    third = amplitudes[24] / amplitudes[8]
                    self.assertAlmostEqual(second, 0.5 if source == 4 else 0, delta=0.002)
                    self.assertAlmostEqual(third, (0, 1/3, 1/9, 1/3)[source - 1], delta=0.002)

    def test_late_pulse_shift_leaves_rectangular_magnitudes_unchanged(self):
        spectra = []
        for pre, falling in ((128, False), (384, True)):
            cfg = acq.Trigger(pre=pre, falling=falling)
            rec = acq.collect(5, 1, simulate, "Mock", trigger=cfg)
            self.assertEqual(rec.trigger_index, pre)
            result = analyze(rec.codes, rec.rate)
            self.assertEqual(result.mean_v, 0.25 + 12 * 0.5 / 512)
            self.assertAlmostEqual(result.amplitudes[128], 0, places=11)
            spectra.append(result.amplitudes)
        for x, y in zip(*spectra):
            self.assertAlmostEqual(x, y, places=11)

    def test_export_all_bins_with_units_provenance_and_no_overwrite(self):
        rec = acq.collect(2, 1, simulate, "Mock", trigger=acq.Trigger(pre=384))
        result = analyze(rec.codes, rec.rate, "Hann")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "spectrum.csv"
            save_spectrum(rec, result, path)
            before = path.read_bytes()
            with self.assertRaises(FileExistsError):
                save_spectrum(rec, analyze(rec.codes, rec.rate), path)
            self.assertEqual(path.read_bytes(), before)
            with path.open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 257)
        self.assertEqual(float(rows[0]["amplitude_v_peak"]), 0)
        self.assertEqual(rows[0]["db_re_1_v_peak"], "")
        self.assertEqual(float(rows[-1]["frequency_hz"]), rec.rate / 2)
        for k, row in enumerate(rows):
            self.assertEqual(int(row["bin"]), k)
            self.assertEqual(float(row["frequency_hz"]), k * rec.rate / 512)
            self.assertEqual(float(row["mean_v"]), 0.5)
            self.assertEqual(row["fft_backend"], "CPU")
            self.assertEqual(row["acquisition"], rec.backend)
            self.assertEqual(row["window"], "Hann")
            self.assertEqual(row["source"], "Square")
            self.assertEqual(int(row["trigger_index"]), 384)
            self.assertEqual(int(row["fft_points"]), 512)
            v = float(row["amplitude_v_peak"])
            self.assertEqual(v, result.amplitudes[k])
            if v == 0:
                self.assertEqual(row["db_re_1_v_peak"], "")
            else:
                self.assertAlmostEqual(float(row["db_re_1_v_peak"]), 20 * math.log10(v))

    def test_rejects_invalid_samples_rates_and_window(self):
        valid = [0] * 512
        for codes in (valid[:-1], valid + [0]):
            with self.assertRaises(ValueError):
                analyze(codes, 1000.0)
        for invalid in (-1, 4096, 1.5, True):
            with self.assertRaises(ValueError):
                analyze([invalid] + valid[1:], 1000.0)
        for rate in (0, -1, math.nan, math.inf, -math.inf):
            with self.assertRaises(ValueError):
                analyze(valid, rate)
        with self.assertRaises(ValueError):
            analyze(valid, 1000.0, "Unsupported")


if __name__ == "__main__":
    unittest.main()
