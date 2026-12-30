"""Repeatable offline tests. Never open a port or configure the board."""
import csv
import math
from pathlib import Path
import random
import struct
import tempfile
import unittest
from unittest.mock import patch
from contextlib import contextmanager

import acquisition as a
import model
import scope


def reply(buf):
    s = 0
    for v in buf:
        s ^= v
    return buf + bytes([s])


def triggered_reply(request, length):
    """Decode the actual C6 wire format and compute the result from a linear stream."""
    assert length == 1033 and request[:1] == b"\xc6"
    assert reply(request[:7]) == request[:8]
    _, src, rate, falling, position, level = struct.unpack_from("<BBBBBH", request)
    assert src <= 6 and rate < 5 and falling < 2 and position < 3 and level < 4096
    assert len(request) == (14 if src == 6 else 8)
    pre = (128, 256, 384)[position]
    # This checks the circular implementation against slicing a complete history.
    # Include enough raw ticks for an edge at n=1023 and the longest post window.
    arm = pre
    if src == 0:
        # Synthetic ramp through possible thresholds. No physical XADC needed.
        samples = list(range(1536))
    elif src == 5:
        samples = [1024]*1536
        samples[700:712] = [3072]*12
    elif src == 6:
        assert request[8:13] == b"\xff"*5
        assert (falling, level, rate) == (1, 2048, 0)
        arm = 450
        # Idle line followed by six 8N1 frames, least significant bit first.
        bits = [1]
        for byte in request[8:]:
            bits.extend([0, *((byte >> i) & 1 for i in range(8)), 1])
        samples = [4095*bit for bit in bits for _ in range(10)]
        samples.extend([4095]*(1536-len(samples)))
    else:
        row = ([round(2048+1200*math.sin(math.tau*k/64)) for k in range(64)],
               [3248]*32+[848]*32,
               [848+75*k for k in range(32)] + [3248-75*k for k in range(32)],
               list(range(848, 848+38*64, 38)))[src-1]
        samples = row*24
    for n in range(arm, 1024):
        prev, now = samples[n-1:n+1]
        crossed = (prev > level >= now) if falling else (prev < level <= now)
        if crossed:
            hit, start = 1, n-pre
            break
    else:
        hit, start = 0, 512
    return reply(b"\x5d" + request[1:7] + bytes([hit]) +
                 struct.pack("<512H", *samples[start:start+512]))


def anomaly_reply(request, length):
    """Reference C7 data using per-sample gates and a bit list for the LFSR."""
    assert len(request) == 4 and length == 1028
    _, fixture, variant, _ = request
    assert fixture <= 6 and variant <= 3
    bits = [int(v) for v in f"{0x2D3 ^ variant:010b}"]
    data = []
    for i in range(512):
        cycle, phase = divmod(i, 64)
        target = cycle == variant+2
        if fixture in (2, 5, 6):
            delay = 10 if fixture == 5 and target else 0
            high = delay <= phase < delay+32 and not (fixture == 2 and target)
            value = 3248 if high else 848
        else:
            value = 2048 + round(1200*math.sin(math.tau*phase/64))
            if fixture == 1 and target and 40 <= phase <= 42:
                value = 4040
            if fixture == 3:
                value += sum(bit << j for j, bit in enumerate(reversed(bits))) - 512
                bits = bits[1:] + [bits[0] ^ bits[3]]
            if fixture == 4:
                value = min(max(value, 1348), 2748)
        data.append(value)
    return reply(bytes([0x5E, fixture, variant])+struct.pack("<512H", *data))


def anomaly_rom_scores(vector):
    """Compute E2 from packed hardware files, independent of the JSON model."""
    def words(name):
        return [int(w, 16) for w in Path(__file__).with_name(name).read_text().split()]
    weights = [struct.unpack("<4b", w.to_bytes(4, "little")) for w in words("fault_weights.mem")]
    biases = [b if b < 32768 else b-65536 for b in words("fault_biases.mem")]
    assert len(weights) == 608 and len(biases) == 44
    outputs = []
    for tile in range(11):
        inputs = vector if tile < 8 else outputs[:32]
        base = tile*64 if tile < 8 else 512+(tile-8)*32
        for lane in range(4):
            z = biases[4*tile+lane] + sum(x*weights[base+i][lane] for i,x in enumerate(inputs))
            if tile < 8:
                # RTL implements the rounded division by 47 via a reciprocal.
                z = (min(5969, max(0, z+23))*2789) >> 17
            outputs.append(z)
    return outputs[32:42]


def simulate(request, length):
    if request[0] == 0xc6:
        return triggered_reply(request, length)
    assert reply(request[:-1]) == request
    if request[0] == 0xC7:
        return anomaly_reply(request, length)
    if request[0] == 0xE2:
        assert len(request) == 66 and length == 45 and max(request[1:65]) <= 16
        logits = anomaly_rom_scores(request[1:65])
        label = logits.index(max(logits[:6]))
        return reply(struct.pack("<BHB10i", 0x62, 1656, label, *logits))
    if request[0]==0xc5:
        assert len(request)==4 and length==1028
        data=a.internal(request[1]) if request[1] else [819]*512
        return reply(bytes([0x5c,*request[1:3]])+struct.pack("<512H",*data))
    assert request[0]==0xe1 and len(request)==66 and length==45
    logits=model.scores(request[1:65])
    return reply(struct.pack("<BHB10i",0x61,1656,logits.index(max(logits)),*logits))


class SignalTests(unittest.TestCase):
    def test_rom_and_classes(self):
        model.verify_roms()
        self.assertEqual(tuple(model.CLASS_NAMES),a.SOURCES[1:5])

    def test_all_rates_and_shapes(self):
        for shape in range(1,5):
            for i,rate in enumerate(a.RATES):
                r=a.collect(shape,i)
                self.assertEqual(r.label,a.SOURCES[shape])
                self.assertAlmostEqual(r.metrics.freq,rate/64,places=6)
                self.assertEqual(r.metrics.scatter,0)
                self.assertEqual(len(r.metrics.x),64)
        self.assertAlmostEqual(a.collect(1,1).metrics.pp,2400/4096)
        self.assertAlmostEqual(a.collect(1,1).metrics.avg,.5)
        self.assertAlmostEqual(a.collect(2,1).metrics.rms,math.hypot(.5,1200/4096))

    def test_noise_dc_undersampling(self):
        rng=random.Random(445)
        for x in ([2000]*512, list(range(512)), [0,4095]*256,
                  [rng.randrange(4000) for _ in range(512)]):
            r=a.measure(x,a.BASE_RATE)
            self.assertIsNone(r.x)
            self.assertTrue(r.issue)
        self.assertTrue(a.measure([4095]*512,a.BASE_RATE).near_rail)
        with self.assertRaises(ValueError):
            a.measure([100]*75,a.BASE_RATE)

    def test_edge_alignment(self):
        x=a.internal(1)
        for falling in (False,True):
            first,t=a.window(x,250,2048,falling)
            self.assertAlmostEqual(t-first,50)
            self.assertEqual(x[int(t)],2048)
            self.assertEqual(x[int(t)+1]<x[int(t)],falling)
        self.assertEqual(a.window(x,250,3900),(0,None))

    def test_800_generated_records(self):
        """End to end, with random periods, phase, gain, offset, duty and noise."""
        rng=random.Random(22)
        for shape in range(4):
            for j in range(200):
                period, phase=rng.uniform(32,140), rng.random()
                peak, dc=rng.uniform(500,1400), rng.uniform(1800,2300)
                duty=rng.uniform(.38,.62)
                codes=[]
                for i in range(512):
                    q=(i/period+phase)%1
                    wave=(math.sin(math.tau*q),1 if q<duty else -1,
                          4*min(q,1-q)-1,2*q-1)[shape]
                    codes.append(round(dc+peak*(wave+rng.gauss(0,0.018))))
                m=a.measure(codes,a.BASE_RATE)
                self.assertIsNotNone(m.x,(shape,j,m.issue))
                self.assertLess(abs(m.period/period-1),.01)
                logits=model.scores(m.x)
                self.assertEqual(logits.index(max(logits)),shape,(shape,j))

    def test_csv_capture(self):
        r=a.collect(3,1)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"trace.csv"
            a.save_csv(r,path)
            with self.assertRaises(FileExistsError):
                a.save_csv(r,path)
            with path.open(newline="") as data:
                rows=list(csv.DictReader(data))
            self.assertEqual(len(rows),512)
            self.assertEqual([int(t["code_12bit"]) for t in rows],r.codes)
            self.assertAlmostEqual(float(rows[-1]["time_s"]),511/r.rate)
            self.assertEqual(rows[-1]["predicted_shape"],"Triangle")


class LinkTests(unittest.TestCase):
    def test_packet_checks(self):
        requests=[]
        def tracked(req,n):
            requests.append((req[0],req[1]))
            return simulate(req,n)
        a.board_check(tracked,"Mock")
        self.assertIn((0xc6,5),requests)
        self.assertIn((0xc6,6),requests)
        r=a.collect(0,0,simulate,"Mock")
        self.assertIsNone(r.label)
        self.assertEqual(r.metrics.pp,0)
        self.assertIsNone(r.cycles)
        with self.assertRaises(ValueError):
            a.collect(0,0)
        with self.assertRaises(ValueError):
            a.infer(simulate,[17]*64)

    def test_corrupt_frames(self):
        def wrong_header(req,n):
            data=simulate(req,n)
            return reply(b"\x9A"+data[1:-1])
        def damaged(req,n):
            data=simulate(req,n)
            return data[:-1]+bytes([data[-1]^2])
        for link in (wrong_header, damaged, lambda req,n: b""):
            with self.assertRaises(ValueError):
                a.capture(link,3,0)
            with self.assertRaises(ValueError):
                a.infer(link,[5]*64)
        def wrong_channel(req,n):
            return reply(b"\x5C\x04"+simulate(req,n)[2:-1])
        with self.assertRaises(ValueError):
            a.capture(wrong_channel,3,0)

    def test_worker_closes_connection(self):
        opened=[]
        @contextmanager
        def mock(_):
            opened.append("open")
            try:
                yield "Mock",simulate
            finally:
                opened.append("closed")
        with patch.object(scope,"open_board",mock):
            worker=scope.Worker()
            try:
                worker.send("connect",8)
                self.assertEqual(worker.outbox.get(timeout=3),("connect",8,"Mock",None,None))
                worker.send("capture",9,4,0)
                r=worker.outbox.get(timeout=3)
                self.assertEqual(r[3].label,"Sawtooth")
                self.assertEqual(r[3].cycles,1656)
                cfg=a.Trigger(falling=True,pre=384,byte=0xa6)
                worker.send("capture",10,6,0,cfg)
                r=worker.outbox.get(timeout=3)
                self.assertIsNone(r[4])
                self.assertEqual((r[3].trigger_index,r[3].decoded),(384,0xa6))
                worker.send("disconnect",11)
                self.assertEqual(worker.outbox.get(timeout=3),("disconnect",11,None,None,None))
                self.assertEqual(opened,["open","closed"])
            finally:
                worker.send("quit",12)
                worker.thread.join(1)


if __name__=="__main__":
    unittest.main()
