"""Signal-only feature extraction and the reference for the second FPGA ROM bank."""
from dataclasses import dataclass
from functools import lru_cache
import json
from math import sqrt
from pathlib import Path
from statistics import median


NAMES = ("Normal", "Spike", "Missing pulse", "Excess noise", "Clipping", "Timing shift")


def _runs(mask):
    start = None
    for i, active in enumerate(mask):
        if active and start is None:
            start = i
        if start is not None and not active:
            yield start, i
            start = None
    if start is not None:
        yield start, len(mask)


@dataclass(frozen=True)
class Profile:
    vector: tuple
    reference: tuple
    residual: tuple
    swing: float
    period: int

    def regions(self, label):
        """Diagnostic overlays, independent of the trained class scores. End is exclusive."""
        if label in (1, 2, 5):
            active = [abs(v) > 0.19 for v in self.residual]
            return tuple(_runs(active))
        if label == 4:
            p = self.reference
            low, high = min(p), max(p)
            flat = [min(high-v,v-low) < 0.02*self.swing and
                    abs(p[(i-1)%len(p)]-p[(i+1)%len(p)]) < 0.022*self.swing
                    for i,v in enumerate(p)]
            return tuple((a,b) for a,b in _runs([flat[i%len(p)] for i in range(512)])
                         if b-a >= max(3, self.period//14))
        return ()


def profile(codes, period=64):
    """Measure a 512-sample record with a known integer cycle length.

    The median across repetitions gives a local reference at each phase.
    Only samples and the expected period enter this function. No source IDs,
    chosen fault, variant number or expected trigger locations are available.
    """
    if type(period) is not int or not 32 <= period <= 96:
        raise ValueError("Use an integer period of 32 through 96 samples.")
    if (len(codes)!=512 or any(type(x) is not int or not 0<=x<=4095 for x in codes)):
        raise ValueError("Expected 512 unsigned 12-bit codes.")
    ref = tuple(median(codes[i::period]) for i in range(period))
    lo,hi = min(ref),max(ref)
    swing = max(1,hi-lo)
    p = [(v-lo)/swing for v in ref]
    delta = tuple((v-ref[i%period])/swing for i,v in enumerate(codes))
    mag = [abs(d) for d in delta]
    ordered = sorted(mag)
    active = list(_runs([v>0.19 for v in mag]))
    lengths = sorted((b-a for a,b in active),reverse=True)+[0,0]
    positive = sum(v>0.19 for v in delta)
    negative = sum(v< -0.19 for v in delta)
    # Features 0..15 describe the residual distribution and event duration.
    raw = [max(mag),max(delta),-min(delta),4*sum(mag)/512,
           4*sqrt(sum(v*v for v in mag)/512),8*ordered[255],
           5*ordered[460],3*ordered[501],sum(v>.065 for v in mag)/256,
           sum(v>.12 for v in mag)/128,(positive+negative)*2/period,
           4*min(positive,negative)/period,
           lengths[0]*2/period,lengths[1]*4/period,len(active)/8,
           abs(positive-negative)*2/period]
    # Features 16..31 describe flat tops, slopes and the distribution of
    # phase values. A healthy square wave also has flat tops, so include
    # smoothness and the number of intermediate values as well.
    slope = [abs(p[i]-p[i-1]) for i in range(period)]
    near = [min(v,1-v) for v in p]
    smooth = [abs(p[(i+1)%period]-p[i-1]) for i in range(period)]
    top = sum(v>.98 and d<.022 for v,d in zip(p,smooth))
    bottom = sum(v<.02 and d<.022 for v,d in zip(p,smooth))
    raw += [sum(v<th for v in near)/period for th in (.02,.06,.15,.30)]
    raw += [max(top,bottom)*3/period,min(top,bottom)*3/period,
            sum(d<.008 for d in slope)/period,sum(d<.018 for d in slope)/period,
            max(slope),max(slope)*6,sum(slope)/4,
            sum(v<.15 and d<.012 for v,d in zip(near,smooth))*3/period,
            sum(v<.10 and d<.04 for v,d in zip(near,smooth))*2/period,
            sum(v>.15 and d>.05 for v,d in zip(near,smooth))/period,
            sum(near)*3/period,abs(sum(p)/period-.5)*4]
    # Features 32..63 describe the strongest positive and negative
    # deviation in each 32-sample region, preserving coarse time order.
    for i in range(0,512,32):
        block=delta[i:i+32]
        raw.extend((max(block),-min(block)))
    encoded=tuple(min(16,max(0,round(16*v))) for v in raw)
    return Profile(encoded,ref,delta,hi-lo,period)


def features(codes, period=64):
    return list(profile(codes,period).vector)


@lru_cache(maxsize=1)
def _bank():
    path=Path(__file__).with_name("fault_model.json")
    m=json.loads(path.read_text(encoding="utf-8"))
    if m["divisor"]!=47 or tuple(m["names"])!=NAMES:
        raise ValueError("Wrong anomaly model bank.")
    return m


def score_with(x,m):
    if len(x)!=64 or any(type(v) is not int or not 0<=v<=16 for v in x):
        raise ValueError("Expected 64 integer features in 0..16.")
    hidden=[]
    for row,b in zip(zip(*m["w1"]),m["b1"],strict=True):
        z=b+sum(v*w for v,w in zip(x,row))
        hidden.append(min(127,max(0,(z+23)//47)))
    return [b+sum(v*w for v,w in zip(hidden,row))
            for row,b in zip(zip(*m["w2"]),m["b2"],strict=True)]


def scores(x):
    return score_with(x,_bank())


def verify_roms():
    m=_bank()
    root=Path(__file__).resolve().parent
    words=[]
    biases=[]
    for layer in (1,2):
        rows=m["w"+str(layer)]
        bs=m["b"+str(layer)]
        for base in range(0,len(bs),4):
            for row in rows:
                words.append(sum((v&255)<<(8*i) for i,v in enumerate(row[base:base+4])))
        biases.extend([v & 65535 for v in bs]+[0]*(-len(bs)%4))
    for fn,expected,n in (("fault_weights.mem",words,608),("fault_biases.mem",biases,44)):
        actual=[int(v,16) for v in (root/fn).read_text().split()]
        if len(actual)!=n or actual!=expected:
            raise ValueError(f"Fault model differs from {fn}")
