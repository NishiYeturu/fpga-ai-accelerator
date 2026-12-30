"""Train a four-class harmonic classifier and export ROMs. Requires NumPy."""
import argparse
import json
import os
from pathlib import Path

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
import numpy as np


def dataset(seed, per_class, noise=0.035):
    rng = np.random.default_rng(seed)
    n = 4*per_class
    y = np.repeat(np.arange(4), per_class)
    t = (np.arange(64)[None,:] / 64 + rng.uniform(0, 1, (n,1))) % 1
    square = np.where(t < rng.uniform(.35,.65,(n,1)), 1., -1.)
    triangle = 1 - 4*np.abs(t-.5)
    ramp = (2*t-1)*rng.choice([-1,1], (n,1))
    values = np.choose(y[:, None], [np.sin(2*np.pi*t), square, triangle, ramp])
    # Mild smoothing over adjacent samples with wraparound at the cycle boundary.
    a = rng.uniform(0,.35,(n,1))
    values = (1-2*a)*values + a*(np.roll(values,1,1) + np.roll(values,-1,1))
    values += rng.normal(size=(n,64))*rng.uniform(0,noise,(n,1))
    # Cover both fixed peak calibration and normalization to measured extrema.
    centered = (values - values.min(axis=1,keepdims=True))*2/np.ptp(values,axis=1,keepdims=True)-1
    values = np.where(rng.random((n,1)) < .5, values, centered)
    values *= rng.uniform(.86,1.05,(n,1))
    return np.clip(np.rint(8+8*values),0,16).astype(np.int32), y


def basis():
    # Four harmonics, each projected onto eight equally spaced phase directions.
    # Each filter has zero DC gain. Larger gains resolve weaker harmonics.
    t = np.arange(64) / 64
    rows = [np.rint(g*np.cos(2*np.pi*(h*t-p/8)))
            for h,g in enumerate((17,31,45,46),1) for p in range(8)]
    w1 = np.stack(rows,axis=1).astype(np.int32)
    assert np.all(w1.sum(axis=0)==0)
    return w1


def hidden(x, w1):
    return np.clip((x@w1+23)//47,0,127)


def fit(h, y):
    # Weight sharing across phases. The phase sum approximates the magnitude.
    rng = np.random.default_rng(419)
    z = h.reshape(-1,4,8).sum(axis=2)/100.
    z = np.column_stack((z, np.ones(len(z))))
    target = np.eye(4)[y]
    w = np.zeros((5,4))
    m, v = np.zeros_like(w), np.zeros_like(w)
    for step in range(1,1201):
        # Deterministic minibatches of independent examples.
        batch = rng.choice(len(z), 256)
        x = z[batch]
        u = x@w
        p = np.exp(u-u.max(axis=1,keepdims=True))
        p /= p.sum(axis=1,keepdims=True)
        grad = x.T@(p-target[batch])/len(batch) + .00001*w
        m = .9*m+.1*grad
        v = .999*v+.001*grad**2
        w -= .065*m/(1-.9**step)/(np.sqrt(v/(1-.999**step))+1e-8)
    # A common shift of the four scores does not change their order.
    # Nonnegative weights and a bias above -32768 guarantee that no unused
    # class can win, even for out-of-distribution inputs.
    w[:4] -= w[:4].min(axis=1,keepdims=True)
    w[-1] -= (w[-1].max()+w[-1].min())/2
    scale = min(127/np.max(w[:4]), 32760/(100*np.max(abs(w[-1]))))
    w2 = np.zeros((32,10),dtype=np.int32)
    b2 = np.full(10,-32768,dtype=np.int32)
    w2[:,:4] = np.rint(np.repeat(w[:4],8,axis=0)*scale)
    b2[:4] = np.rint(w[-1]*100*scale)
    return w2, b2


def export(model, target):
    words, bias = [], []
    for layer in (1,2):
        rows = model["w"+str(layer)]
        b = model["b"+str(layer)]
        for k in range(0,len(b),4):
            for row in rows:
                assert all(-128 <= w <= 127 for w in row)
                words.append(sum((w & 255) << (8*i) for i,w in enumerate(row[k:k+4])))
        assert all(-32768 <= v <= 32767 for v in b)
        bias.extend([v & 65535 for v in b] + [0]*(-len(b)%4))
    assert len(words)==608 and len(bias)==44
    target.mkdir(parents=True, exist_ok=True)
    (target/"model.json").write_text(json.dumps(model,separators=(",",":"))+"\n",encoding="utf-8")
    for name, data, width in (("weights",words,8),("biases",bias,4)):
        (target/(name+".mem")).write_text("".join(f"{v:0{width}x}\n" for v in data),
                                          encoding="ascii",newline="\n")


def held_out(seen, seed, noise):
    """Filter exact duplicates after quantization, including across trials."""
    tx,ty = dataset(seed,1500,noise)
    counts = [0]*4
    keep = []
    for i,label in enumerate(ty):
        key = tx[i].tobytes()
        if key in seen or counts[label] == 1000:
            continue
        seen.add(key)
        counts[label] += 1
        keep.append(i)
    assert counts == [1000]*4
    return tx[keep],ty[keep]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,default=Path(__file__).resolve().parent/"retrained")
    args = parser.parse_args()
    x,y = dataset(173,3000)
    w1 = basis()
    w2,b2 = fit(hidden(x,w1),y)
    model = dict(w1=w1.tolist(),b1=[0]*32,w2=w2.tolist(),b2=b2.tolist(),divisor=47)
    print("Readout weights",w2[::8,:4], "biases",b2[:4])
    seen = {row.tobytes() for row in x}
    for seed,noise in ((823,.035),(712,.09),(2701,.23)):
        tx,ty = held_out(seen,seed,noise)
        pred = (hidden(tx,w1)@w2+b2).argmax(axis=1)
        cm = np.bincount(4*ty+pred,minlength=16).reshape(4,4)
        print("Noise bound",noise,"Correct",int(np.sum(pred==ty)),"/",len(ty))
        print(cm)
    export(model,args.out)
