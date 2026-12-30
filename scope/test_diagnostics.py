"""Offline diagnosis tests, including simulated C5, C7 and E2 exchanges."""
import struct
import unittest

import acquisition as a
from diagnostics import diagnose
import fault_link
import fault_model
from test_scope import reply, simulate


def expected_regions(case, variation):
    """Intervals in sample numbers. The upper bound is exclusive."""
    start = (2+variation)*64
    if case == 1:
        return ((start+40, start+43),)
    if case == 2:
        return ((start, start+32),)
    if case == 4:
        return tuple((i+8, i+25) for i in range(0, 512, 32))
    if case == 5:
        return ((start, start+10), (start+32, start+42))
    return ()


class DiagnosisTests(unittest.TestCase):
    def test_all_demo_predictions_and_sample_intervals(self):
        for case, expected in enumerate((0, 1, 2, 3, 4, 5, 0)):
            for variation in range(4):
                with self.subTest(case=case, variation=variation):
                    preview = diagnose(case, variation)
                    board = diagnose(case, variation, exchange=simulate, port="Mock")
                    codes = fault_link.demo(case, variation)
                    profile = fault_model.profile(codes)
                    scores = tuple(fault_model.scores(profile.vector))
                    for result in (preview, board):
                        self.assertIsNone(result.issue)
                        self.assertEqual(result.record.codes, codes)
                        self.assertEqual(result.record.source, 7+case)
                        self.assertEqual(result.profile, profile)
                        self.assertEqual(result.label, expected)
                        self.assertEqual(result.scores, scores)
                        self.assertEqual(result.regions, expected_regions(case, variation))
                    self.assertIsNone(preview.cycles)
                    self.assertEqual(board.cycles, 1656)

    def test_signed_residual_millivolts_and_rms(self):
        result = diagnose(5)
        mv = 2400*1000/4096
        expected = [0.0]*512
        expected[128:138] = [-mv]*10
        expected[160:170] = [mv]*10
        self.assertEqual(result.residual_mv, tuple(expected))
        self.assertAlmostEqual(result.rms_mv, mv*(20/512)**0.5)

    def test_prediction_uses_samples_when_case_and_variation_disagree(self):
        codes = fault_link.demo(5, 3)
        requests = []

        def swap(req, length):
            requests.append(req)
            if req[0] == 0xC7:
                # Keep the requested headers and replace only the sample payload.
                self.assertEqual(req, reply(b"\xc7\x01\x00"))
                return reply(b"\x5e\x01\x00"+struct.pack("<512H", *codes))
            return simulate(req, length)

        result = diagnose(1, 0, exchange=swap, port="Mock")
        self.assertEqual([r[0] for r in requests], [0xC7, 0xE2])
        self.assertEqual(requests[1], reply(b"\xe2"+bytes(fault_model.features(codes))))
        self.assertEqual(result.record.codes, codes)
        self.assertEqual(result.label, 5)
        self.assertEqual(result.regions, expected_regions(5, 3))

    def test_corrupt_nonwinning_score_with_valid_checksum(self):
        def corrupt(req, length):
            frame = simulate(req, length)
            if req[0] == 0xE2:
                # A one-bit change to class 0 leaves the class 1 argmax intact.
                self.assertEqual(frame[3], 1)
                frame = reply(frame[:4]+bytes((frame[4]^1,))+frame[5:-1])
            return frame

        with self.assertRaisesRegex(ValueError, "score"):
            diagnose(1, exchange=corrupt, port="Mock")

    def external(self, codes, period, expected_commands):
        commands = []

        def exchange(req, length):
            commands.append(req[0])
            if req[0] == 0xC5:
                self.assertEqual(req, reply(b"\xc5\x00\x01"))
                self.assertEqual(length, 1028)
                return reply(b"\x5c\x00\x01"+struct.pack("<512H", *codes))
            return simulate(req, length)

        result = diagnose(7, period=period, exchange=exchange, port="Mock")
        self.assertEqual(commands, expected_commands)
        self.assertEqual(result.record.codes, codes)
        self.assertEqual((result.record.source, result.record.rate), (0, a.RATES[1]))
        return result

    def test_external_requires_board_and_valid_period(self):
        with self.assertRaises(ValueError):
            diagnose(7)
        for period in (31, 97, 64.5, True):
            with self.subTest(period=period), self.assertRaises(ValueError):
                diagnose(7, period=period, exchange=simulate, port="Mock")

    def test_external_low_swing_prevents_inference_even_with_one_outlier(self):
        for swing in (0, 199):
            codes = [1700+swing*(i%64 < 32) for i in range(512)]
            codes[47] = 4013
            result = self.external(codes, 64, [0xC5])
            self.assertTrue(result.issue)
            self.assertIsNone(result.label)
            self.assertFalse(result.scores)
            self.assertFalse(result.regions)
            self.assertIsNone(result.cycles)

    def test_external_missing_pulse_at_custom_period_and_minimum_swing(self):
        for period in (32, 55, 96):
            with self.subTest(period=period):
                codes = [1450+200*(i%period < period//2) for i in range(512)]
                codes[2*period:3*period] = [1450]*period
                result = self.external(codes, period, [0xC5, 0xE2])
                self.assertIsNone(result.issue)
                self.assertEqual(result.label, 2)
                self.assertEqual(result.profile, fault_model.profile(codes, period))
                self.assertEqual(result.regions, ((2*period, 2*period+period//2),))
                self.assertEqual(result.cycles, 1656)


if __name__ == "__main__":
    unittest.main()
