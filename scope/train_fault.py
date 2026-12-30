"""Reproduce training and evaluation of the six-class fixed-point detector."""
import argparse
from pathlib import Path
import os
import tempfile
import shutil

os.environ["OPENBLAS_NUM_THREADS"]="1"
os.environ["MKL_NUM_THREADS"]="1"
import numpy as np
import train
from fault_model import NAMES, features, score_with


def generate(rng, label, periods, harder=False):
    """Generate randomized records independently of the board's replay logic."""
    period=int(rng.choice(periods))
    phase=int(rng.integers(period))
    n=np.arange(512)
    kind=int(rng.integers(4))
    if label in (2,5):
        kind=1
    if label==4:
        kind=int(rng.choice([0,2]))
    half=int(round(period*rng.uniform(.36,.64)))
    center=rng.uniform(1620,2480)
    amplitude=rng.uniform(640,1300)
    k=(n+phase)%period
    cycle=(n+phase)//period
    event=int(rng.integers(1,511//period))
    t=k/period
    if kind==0:
        wave=np.sin(2*np.pi*t)
    elif kind==1:
        delay=int(round(period*rng.uniform(.07 if not harder else .035,.24)))
        pos=(k-delay*(cycle==event))%period if label==5 else k
        wave=np.where(pos<half,1.,-1.)
        if label==2:
            wave[cycle==event]=-1
    elif kind==2:
        wave=1-4*np.abs(t-.5)
    else:
        wave=2*t-1
    if label==4:
        rail=rng.uniform(.48,.82 if not harder else .92)
        lo,hi=rng.choice([(-1.,rail),(-rail,1.),(-rail,rail)])
        wave=np.clip(wave,lo,hi)
    codes=center+amplitude*wave
    if label==1:
        i=int(rng.integers(6,505))
        length=int(rng.integers(1,5))
        direction=1 if codes[i]<center else -1
        codes[i:i+length]+=direction*amplitude*rng.uniform(.66 if not harder else .45,1.75)
    sigma=rng.uniform(.0001,.012 if not harder else .023)
    if label==3:
        sigma=rng.uniform(.115 if not harder else .06,.32)
    codes+=rng.normal(0,sigma*amplitude,512)
    return np.clip(np.rint(codes),0,4095).astype(int).tolist(),period


def dataset(seed,count,periods,harder=False):
    rng=np.random.default_rng(seed)
    xs,ys=[],[]
    for label in range(6):
        for _ in range(count):
            codes,period=generate(rng,label,periods,harder)
            xs.append(features(codes,period))
            ys.append(label)
    return np.array(xs,dtype=np.int32),np.array(ys)


def fit(qx,y):
    """Train a dense ReLU layer and six logits with Adam. Quantize for the mesh."""
    rng=np.random.default_rng(2938)
    x=qx.astype(float)/16
    params=[rng.normal(0,.17,(64,32)),np.zeros(32),rng.normal(0,.2,(32,6)),np.zeros(6)]
    m=[np.zeros_like(w) for w in params]
    v=[np.zeros_like(w) for w in params]
    for step in range(1,1501):
        ix=rng.integers(len(x),size=160)
        a=x[ix]
        w,b,u,d=params
        h=np.maximum(0,a@w+b)
        logits=h@u+d
        p=np.exp(logits-logits.max(axis=1,keepdims=True))
        g=(p/p.sum(axis=1,keepdims=True)-np.eye(6)[y[ix]])/len(ix)
        dh=(g@u.T)*(h>0)
        grads=[a.T@dh+.00025*w,dh.sum(axis=0),h.T@g+.00025*u,g.sum(axis=0)]
        for i,grad in enumerate(grads):
            m[i]=.9*m[i]+.1*grad
            v[i]=.999*v[i]+.001*grad**2
            params[i]-=.008*m[i]/(1-.9**step)/(np.sqrt(v[i]/(1-.999**step))+1e-8)
    w,b,u,d=params
    gain=min(30.,125/np.max(x@w+b),126*16/(47*np.max(np.abs(w))))
    w1=np.rint(w*47*gain/16).astype(int)
    b1=np.rint(b*47*gain).astype(int)
    # Shift every output by the same value. Only six classes compete.
    u-=u.min(axis=1,keepdims=True)
    d-=d.min()
    factor=min(127/u.max(),32760/max(1,gain*d.max()))
    w2=np.zeros((32,10),dtype=int)
    b2=np.full(10,-32768,dtype=int)
    w2[:,:6]=np.rint(u*factor).astype(int)
    b2[:6]=np.rint(d*gain*factor).astype(int)
    return dict(w1=w1.tolist(),b1=b1.tolist(),w2=w2.tolist(),b2=b2.tolist(),
                divisor=47,names=list(NAMES))


def evaluate(model,x,y):
    h=np.clip(
        (x@np.array(model["w1"])+np.array(model["b1"])+23)//47,0,127)
    logits=h@np.array(model["w2"])+np.array(model["b2"])
    for row,s in zip(x[::19],logits[::19]):
        assert score_with(row.tolist(),model)==s.tolist()
    pred=logits.argmax(axis=1)
    assert pred.max()<6
    print("Correct",int((pred==y).sum()),"/",len(y),flush=True)
    print(np.bincount(6*y+pred,minlength=36).reshape(6,6),flush=True)


def run(out):
    if out.exists():
        raise FileExistsError("Choose a new training directory with --out.")
    periods=tuple(range(32,97,2))
    x,y=dataset(4017,1100,periods)
    mdl=fit(x,y)
    print("Synthetic signals with known periods. True class by row, prediction by column.")
    print("Class order", " / ".join(NAMES))
    seen={bytes(q.tolist()) for q in x}
    print("Training set,",len(seen),"unique quantized inputs",flush=True)
    evaluate(mdl,x,y)
    out.mkdir(exist_ok=False,parents=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        train.export(mdl,Path(tmp))
        for name in ("model.json","biases.mem","weights.mem"):
            shutil.copyfile(Path(tmp)/name,out/("fault_"+name))
    print("ROM export complete",flush=True)
    for seed,hard in ((6501,False),(2631,True)):
        tx,ty=dataset(seed,400,tuple(range(33,96,2)),hard)
        print("Test seed",seed,"harder",hard,"on unseen odd periods",flush=True)
        evaluate(mdl,tx,ty)
        # Different raw traces can collapse onto the same integer features.
        # Audit only the first instance of each previously unseen vector too.
        keep=[]
        for i,q in enumerate(tx):
            key=bytes(q.tolist())
            if key not in seen:
                keep.append(i)
                seen.add(key)
        print("Unique vectors absent from all preceding sets",flush=True)
        evaluate(mdl,tx[keep],ty[keep])


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,default=Path("retrained_fault"))
    run(parser.parse_args().out)
