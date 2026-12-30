"""Offline tests for anomaly acquisition and inference. No physical port is opened."""
import random
import struct
import unittest

import acquisition as a
import fault_link as link
from test_scope import reply, simulate


class FaultTransportTests(unittest.TestCase):
    def test_all_traces_against_independent_generator(self):
        for case in range(7):
            for variant in range(4):
                with self.subTest(case=case, variant=variant):
                    cpu = link.capture(case, variant)
                    board = link.capture(case, variant, simulate, "Fixture")
                    self.assertEqual((board.backend, cpu.backend), ("FPGA Fixture", "CPU preview"))
                    self.assertEqual(len(board.codes), 512)
                    self.assertEqual(cpu.codes, board.codes)
                    self.assertEqual(cpu.metrics, board.metrics)
                    self.assertEqual((board.source, board.rate), (7+case, a.RATES[1]))
                    self.assertEqual((board.label, board.scores, board.cycles, board.hit,
                                      board.trigger, board.trigger_index, board.decoded), (None,)*7)

    def test_each_affected_cycle(self):
        self.assertEqual(link.demo(0), a.internal(1))
        self.assertEqual(link.demo(6), a.internal(2))
        for variant in range(4):
            start = 64*(variant+2)
            for case, clean, changes in [
                    (1, 0, range(40, 43)),
                    (2, 6, range(32)),
                    (5, 6, [*range(10), *range(32, 42)])]:
                base = link.demo(clean)
                trace = link.demo(case, variant)
                self.assertEqual([i for i, v in enumerate(trace) if v != base[i]],
                                 [start+j for j in changes])
        self.assertEqual(len({tuple(link.demo(3, v)) for v in range(4)}), 4)
        self.assertEqual((min(link.demo(4)), max(link.demo(4))), (1348, 2748))

    def test_reject_invalid_settings_before_io(self):
        def unexpected(*_):
            self.fail("Invalid inputs reached the transport")
        for invalid in (-1, 7, True, 2.0, None, "1"):
            with self.assertRaises(ValueError):
                link.demo(invalid)
            with self.assertRaises(ValueError):
                link.capture(invalid, exchange=unexpected)
        for invalid in (-1, 4, False, 1.0, None, "3"):
            with self.assertRaises(ValueError):
                link.demo(1, invalid)
            with self.assertRaises(ValueError):
                link.capture(1, invalid, exchange=unexpected)
        for x in (None, [], [0]*63, [16]*65, [0.0]*64, [True]*64, [-1]*64, [17]*64):
            with self.assertRaises(ValueError):
                link.infer(unexpected, x)

    def test_capture_rejects_bad_frames(self):
        good = simulate(reply(bytes((0xC7, 5, 2))), 1028)
        damaged = [b"", good[:-1], good + b"\0", good[:-1]+bytes((good[-1]^1,))]
        for index in range(3):
            # Repair the checksum after changing the header, case or variation.
            damaged.append(reply(good[:index]+bytes((good[index]^1,))+good[index+1:-1]))
        damaged.append(reply(good[:3]+b"\x00\x10"+good[5:-1]))
        for packet in damaged:
            with self.assertRaises(ValueError):
                link.capture(5, 2, lambda req,n: packet)

    def test_capture_uses_received_samples(self):
        def changed(req, n):
            self.assertEqual(req, reply(b"\xC7\x01\x03"))
            frame = simulate(req, n)
            return reply(frame[:3]+struct.pack("<H", 1337)+frame[5:-1])
        rec = link.capture(1, 3, changed)
        self.assertEqual(rec.codes[0], 1337)
        self.assertNotEqual(rec.codes, link.demo(1, 3))

    def test_inference_protocol_and_signed_tie(self):
        vector = [0, 1, 7, 16]*16
        # The first best real class wins, even with larger padding columns.
        scores = [-65540, -9, -3, -7, -3, -8] + [0]*4
        def exchange(req,n):
            self.assertEqual(req, reply(b"\xE2" + bytes(vector)))
            self.assertEqual(n, 45)
            return reply(struct.pack("<BHB10i", 0x62, 1656, 2, *scores))
        self.assertEqual(link.infer(exchange, vector), (2, scores, 1656))

    def test_inference_rejects_bad_frames(self):
        def packet(header=0x62, clocks=1656, label=0, winning=0):
            scores = [-300]*10
            scores[winning] = 100
            return reply(struct.pack("<BHB10i", header, clocks, label, *scores))
        good = packet()
        for data in (b"", good[:-1], good+b"\0", good[:-1]+bytes((good[-1]^1,)),
                     packet(header=0x61), packet(clocks=1655), packet(label=1),
                     packet(label=6, winning=6), packet(winning=5)):
            with self.assertRaises(ValueError):
                link.infer(lambda req,n: data, [16]*64)


class FaultBoardTests(unittest.TestCase):
    def test_packed_rom_against_reference(self):
        import fault_model
        rng = random.Random(154)
        vectors = [[0]*64, [16]*64] + [[rng.randrange(17) for _ in range(64)] for _ in range(24)]
        for x in vectors:
            label, scores, _ = link.infer(simulate, x)
            self.assertEqual(scores, list(fault_model.scores(x)))
            self.assertEqual(label, scores.index(max(scores[:6])))

    def test_digital_board_self_check(self):
        messages, commands = [], []
        def track(req,n):
            commands.append(req[0])
            return simulate(req, n)
        link.board_check(track, "Mock", messages.append)
        self.assertEqual(commands, [0xC7, 0xE2]*7)
        self.assertEqual(len(messages), 7)

    def test_board_check_compares_actual_codes_and_nonwinning_scores(self):
        def bad_sample(req, n):
            frame = simulate(req, n)
            if req[0] == 0xC7:
                return reply(frame[:3]+bytes((frame[3]^1,))+frame[4:-1])
            return frame
        def bad_score(req, n):
            frame = simulate(req, n)
            if req[0] == 0xE2:
                # Change an unused output without altering the top prediction.
                return reply(frame[:40]+struct.pack("<i", -2_000_000))
            return frame
        with self.assertRaisesRegex(ValueError, "samples"):
            link.board_check(bad_sample, "Mock")
        with self.assertRaisesRegex(ValueError, "score mismatch"):
            link.board_check(bad_score, "Mock")

    def test_detector_sees_samples_only_across_all_variants(self):
        import fault_model
        for case in range(7):
            for variant in range(4):
                with self.subTest(case=case, variant=variant):
                    rec = link.capture(case, variant, simulate)
                    x = fault_model.features(rec.codes)
                    label, scores, cycles = link.infer(simulate, x)
                    self.assertEqual(scores, list(fault_model.scores(x)))
                    self.assertEqual(label, 0 if case == 6 else case)
                    self.assertEqual(cycles, 1656)


if __name__ == "__main__":
    unittest.main()
