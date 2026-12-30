"""Offline C6 protocol, edge placement, UART decoding and CSV regression tests."""
import csv
from pathlib import Path
import tempfile
import unittest

import acquisition as a
from test_scope import reply, simulate


def fake_capture(src, trigger, rate=0, link=simulate):
    return a.collect(src, rate, exchange=link, port="Mock", trigger=trigger)


def csv_rows(record):
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "trace.csv"
        a.save_csv(record, path)
        with path.open(newline="", encoding="utf-8") as data:
            return list(csv.DictReader(data))


class TriggerTests(unittest.TestCase):
    def test_legacy_records_have_no_hardware_marker(self):
        for link in (simulate, None):
            r = a.collect(2, 3, link, "Mock")
            self.assertEqual((r.trigger, r.hit, r.trigger_index, r.decoded), (None,)*4)

    def test_periodic_sources_both_slopes(self):
        for source in range(1, 5):
            for falling in (False, True):
                for pre in (128, 256, 384):
                    with self.subTest(source=source, falling=falling, pre=pre):
                        cfg = a.Trigger(level=2101, falling=falling, pre=pre)
                        r = fake_capture(source, cfg, source)
                        cpu = a.collect(source, source, trigger=cfg)
                        for record in (r, cpu):
                            self.assertEqual(record.trigger, cfg)
                            self.assertIs(record.hit, True)
                            self.assertEqual(record.trigger_index, pre)
                            self.assertEqual(record.label, a.SOURCES[source])
                            self.assertEqual(record.rate, a.RATES[source])
                            prev, now = record.codes[pre-1:pre+1]
                            self.assertTrue(prev > 2101 >= now if falling else prev < 2101 <= now)
                        self.assertEqual(cpu.codes, r.codes)
                        self.assertEqual(cpu.scores, r.scores)

    def test_late_pulse_after_wrap_and_level_equality(self):
        for pre in (128, 256, 384):
            for falling, level in ((False, 3072), (True, 1024)):
                cfg = a.Trigger(level=level, falling=falling, pre=pre)
                first = pre-12 if falling else pre
                expected = [1024]*512
                expected[first:first+12] = [3072]*12
                for r in (fake_capture(5, cfg), a.collect(5, 0, trigger=cfg)):
                    self.assertIs(r.hit, True)
                    self.assertEqual(r.trigger_index, pre)
                    self.assertEqual(r.codes, expected)
                    self.assertIsNone(r.label)

    def test_timeout_has_latest_512_samples_without_trigger_timestamp(self):
        for falling, level in ((False, 1024), (True, 3072), (False, 3500)):
            cfg = a.Trigger(level=level, falling=falling)
            for r in (fake_capture(5, cfg), a.collect(5, 0, trigger=cfg)):
                self.assertIs(r.hit, False)
                self.assertIsNone(r.trigger_index)
                self.assertEqual(r.codes, [1024]*188 + [3072]*12 + [1024]*312)
        self.assertTrue(all(not row["trigger_time_s"] and not row["trigger_index"]
                            for row in csv_rows(r)))

    def test_adc_accepts_first_and_last_eligible_tick(self):
        # The fake XADC stream rises by one code per tick. No physical input.
        for level, hit in ((255, False), (256, True), (1023, True), (1024, False)):
            r = fake_capture(0, a.Trigger(level=level))
            self.assertIs(r.hit, hit)
            self.assertEqual(r.trigger_index, 256 if hit else None)
            start = level-256 if hit else 512
            self.assertEqual(r.codes, list(range(start, start+512)))

    def test_invalid_settings_never_reach_transport(self):
        def unexpected(*_):
            self.fail("Invalid settings reached transport")
        for args in (dict(level=-1), dict(level=4096), dict(pre=129), dict(byte=256),
                     dict(byte=-1), dict(falling="rising")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                fake_capture(5, a.Trigger(**args), link=unexpected)
        for rate, cfg in ((1, a.Trigger(falling=True)), (0, a.Trigger()),
                          (0, a.Trigger(level=1700, falling=True))):
            with self.assertRaises(ValueError):
                fake_capture(6, cfg, rate=rate, link=unexpected)
        with self.assertRaises(ValueError):
            a.collect(0, 0, trigger=a.Trigger())  # Never fabricate an external input.

    def test_rejects_corrupt_frames_and_mismatched_echo(self):
        def check(modify):
            def bad_link(req, length):
                return modify(simulate(req, length))
            with self.assertRaises(ValueError):
                fake_capture(5, a.Trigger(), link=bad_link)
        check(lambda frame: frame[:-1])
        check(lambda frame: frame[:-1]+bytes([frame[-1]^1]))
        # Alter one header field at a time and repair the XOR to test semantics.
        for pos in range(7):
            with self.subTest(pos=pos):
                check(lambda f: reply(f[:pos]+bytes([f[pos]^1])+f[pos+1:-1]))
        check(lambda f: reply(f[:7]+b"\x02"+f[8:-1]))  # Invalid hit flag
        check(lambda f: reply(f[:8]+b"\x00\x10"+f[10:-1]))  # Code 4096
        check(lambda f: reply(f[:8]+b"\x00\x04"*512))  # Hit without an actual edge


class UartTests(unittest.TestCase):
    def test_all_256_bytes_are_sampled_lsb_first(self):
        for byte in range(256):
            pre = (128, 256, 384)[byte % 3]
            cfg = a.Trigger(falling=True, pre=pre, byte=byte)
            r = fake_capture(6, cfg)
            self.assertEqual(r.rate, 10_000_000)
            self.assertIs(r.hit, True)
            self.assertEqual(r.trigger_index, pre)
            self.assertIsNone(r.label)
            self.assertIsNone(r.metrics)
            self.assertEqual(r.decoded, byte)
            self.assertEqual(r.codes, a.collect(6, 0, trigger=cfg).codes)
            bits = [(byte >> i) & 1 for i in range(8)]
            self.assertEqual(r.codes[pre+5:pre+100:10], [0, *[4095*b for b in bits], 4095])

    def test_decoded_byte_comes_from_samples(self):
        def changed(req, n):
            self.assertEqual(req, reply(bytes([0xc6, 6, 0, 1, 1, 0, 8]))+b"\xff"*5+b"\x55")
            return simulate(req[:-1]+b"\xa5", n)
        r = fake_capture(6, a.Trigger(falling=True), link=changed)
        self.assertEqual(r.decoded, 0xa5)
        row = csv_rows(r)[0]
        self.assertEqual((int(row["sent_byte"]), int(row["uart_byte"])), (0x55, 0xa5))

    def test_noise_framing_and_timeout(self):
        cfg = a.Trigger(falling=True, byte=0x55)

        def alter(start, replacement):
            def link(req, n):
                frame = simulate(req, n)
                offset = 8 + 2*(cfg.pre+start)
                return reply(frame[:offset]+replacement+frame[offset+len(replacement):-1])
            return fake_capture(6, cfg, link=link)

        self.assertEqual(alter(15, b"\0\0").decoded, 0x55)  # Majority vote rejects a glitch.
        self.assertIsNone(alter(90, b"\0\0"*10).decoded)     # Missing stop bit.
        with self.assertRaises(ValueError):
            alter(20, b"\x01\0")  # Legal analog code but invalid for this digital probe.

        def idle(req, n):
            return reply(simulate(req, n)[:7]+b"\0"+b"\xff\x0f"*512)

        r = fake_capture(6, cfg, link=idle)
        self.assertEqual((r.hit, r.trigger_index, r.decoded), (False, None, None))

    def test_logic_export_uses_relative_time_and_no_fake_voltage(self):
        r = fake_capture(6, a.Trigger(falling=True, pre=128))
        rows = csv_rows(r)
        self.assertEqual(len(rows), 512)
        self.assertEqual([int(t["logic"]) for t in rows], [code//4095 for code in r.codes])
        for i in (0, 127, 128, 129, 511):
            self.assertEqual(rows[i]["nominal_v"], "")
            self.assertEqual(int(rows[i]["trigger_index"]), 128)
            self.assertAlmostEqual(float(rows[i]["trigger_time_s"]), (i-128)/r.rate, places=12)
            self.assertTrue(rows[i]["uart_byte"])


if __name__ == "__main__":
    unittest.main()
