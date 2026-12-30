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


def simulate(request, length):
    assert reply(request[:-1]) == request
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
        self.assertEqual(tuple(model.CLASS_NAMES),a.SOURCES[1:])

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
        a.board_check(simulate,"Mock")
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
                worker.send("disconnect",10)
                self.assertEqual(worker.outbox.get(timeout=3),("disconnect",10,None,None,None))
                self.assertEqual(opened,["open","closed"])
            finally:
                worker.send("quit",11)
                worker.thread.join(1)


if __name__=="__main__":
    unittest.main()
