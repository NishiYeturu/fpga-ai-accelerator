"""Render a synchronized record overview, calibrated FFT bins and a frequency cursor."""
from dataclasses import dataclass
from math import floor, log10

from spectrum import db


GRID, MUTED, TEAL, AMBER = "#263850", "#a1b5cc", "#53edd4", "#ffc676"
LIGHT, BLUE, DARK = "#f1f6ff", "#85baff", "#0a1422"
FONT = ("Consolas", -12)
LABEL = ("Segoe UI", -12, "bold")
MARKER = ("Consolas", -13, "bold")


def freq(hz):
    if hz is None:
        return "—"
    return f"{hz/1000:.3f} kHz" if hz >= 1000 else f"{hz:.2f} Hz"


def voltage(v):
    if v == 0:
        return "0 V"
    if v < 1e-3:
        return f"{v*1e6:.2g} µV" if v >= 1e-7 else "<0.1 µV"
    return f"{v*1000:.1f} mV"


def _upper(value):
    # Use a readable linear range, leaving space for a label above a peak.
    value = max(0.001, value*1.15)
    unit = 10**floor(log10(value))
    return next(unit*s for s in (1, 1.25, 1.6, 2, 2.5, 3.2, 4, 5, 6.4, 8, 10)
                if unit*s >= value)


@dataclass
class Axes:
    left: int
    right: int
    top: int
    bottom: int
    last: int
    log: bool
    ymax: float

    def x(self, k):
        return self.left + (self.right-self.left)*k/self.last

    def y(self, v):
        if self.log:
            frac = max(0.0, 1+db(v)/100) if v else 0.0
        else:
            frac = v/self.ymax
        return self.bottom-(self.bottom-self.top)*frac


def _overview(c, rec, ax):
    """Plot the actual 512 samples from the same frame on a fixed 0–1 V scale."""
    l, r, t, b = ax.left, ax.right, 31, ax.top-52
    c.create_text(l,16,text="TIME DOMAIN",font=LABEL,anchor="w",fill=BLUE)
    c.create_text(r,16,text=f"512 samples    ·    {512000/rec.rate:.3f} ms    ·    {rec.metrics.pp:.4f} V pp",
                  font=FONT,anchor="e",fill=MUTED)
    for tick in range(9):
        x=l+tick*(r-l)/8
        c.create_line(x,t,x,b,fill="#1b2d43")
    for v in (0,0.5,1):
        y=b-(b-t)*v
        c.create_line(l,y,r,y,fill=GRID)
        if v!=0.5:
            c.create_text(l-9,y,text=f"{v} V",font=FONT,anchor="e",fill=MUTED)
    trace=[]
    for i,code in enumerate(rec.codes):
        trace.extend((l+i*(r-l)/511, b-code*(b-t)/4096))
    c.create_line(*trace,fill=BLUE,width=2,joinstyle="round")


def _grid(c, ax, spec):
    l,r,t,b=ax.left,ax.right,ax.top,ax.bottom
    unit = "dB re 1 V peak" if ax.log else "V peak"
    c.create_text(l,t-24,text=f"FREQUENCY DOMAIN    /    {unit}",anchor="w",fill=TEAL,font=LABEL)
    c.create_text(r,t-24,text=f"{spec.window}    ·    {freq(ax.last*spec.bin_hz)} span",
                  anchor="e",fill=MUTED,font=FONT)
    for j in range(9):
        x=ax.x(j*ax.last/8)
        c.create_line(x,t,x,b,fill=GRID)
        if j%2==0:
            f=j*ax.last*spec.bin_hz/8
            c.create_text(x,b+19,text=freq(f) if f else "0 Hz",fill=MUTED,font=FONT,
                          anchor="e" if j==8 else "center")
    count=5 if ax.log else 4
    for j in range(count+1):
        y=b-(b-t)*j/count
        label=str(-100+j*20) if ax.log else f"{ax.ymax*j/count:.4g}"
        c.create_line(l,y,r,y,fill=GRID if j else "#43607e")
        c.create_text(l-9,y,text=label,fill=MUTED,font=FONT,anchor="e")


def _peaks(c, ax, spec):
    """Tag a few local maxima. Never relabel a side bin as a harmonic."""
    a=spec.amplitudes
    if spec.peak_bin is None:
        c.create_text(ax.x(ax.last/2),(ax.top+ax.bottom)/2,text="Constant input   ·   No AC peak",
                      fill=MUTED,font=MARKER)
        return
    offscreen=spec.peak_bin>ax.last
    if offscreen:
        c.create_text(ax.right-7,ax.top+15,anchor="e",font=LABEL,fill=AMBER,
                      text="Peak outside view   ·   Choose Full")
    threshold=spec.peak_v*(0.05 if not ax.log else 0.01)
    if ax.log:
        threshold=max(threshold,1e-5)
    candidates=[i for i in range(1,ax.last+1) if a[i]>=threshold and a[i]>a[i-1]
                and (i==len(a)-1 or a[i]>=a[i+1])]
    used=[]
    for k in sorted(candidates, key=a.__getitem__,reverse=True):
        x,y=ax.x(k),ax.y(a[k])
        xc=min(ax.right-39,max(ax.left+39,x))
        yc=y-18
        if offscreen and xc>ax.right-235 and yc<ax.top+31:
            continue
        if any(abs(xc-u)<87 for u in used):
            continue
        # Keep labels off adjacent, taller lines when the plot is dense.
        if any(ax.y(a[j]) < yc+9 and abs(ax.x(j)-xc)<41
               for j in range(1,ax.last+1) if j!=k):
            continue
        color=AMBER if k==spec.peak_bin else LIGHT
        c.create_oval(x-3.5,y-3.5,x+3.5,y+3.5,fill=color,outline=DARK)
        c.create_text(xc,yc,text=freq(k*spec.bin_hz),font=MARKER,fill=color)
        used.append(xc)
        if len(used)==4:
            break


def draw_spectrum(c,rec,spec,w,h,full,log,stats,info):
    a=spec.amplitudes
    last=256 if full else 64
    ax=Axes(67,w-25,min(174,max(128,round(h*0.33))),h-39,last,bool(log),_upper(max(a[:last+1])))
    _overview(c,rec,ax)
    _grid(c,ax,spec)
    width=max(1,min(9,(ax.right-ax.left)/last*0.66))
    for k in range(1,last+1):
        x,y=ax.x(k),ax.y(a[k])
        if y>ax.bottom-0.45:
            continue
        color=AMBER if k==spec.peak_bin else TEAL
        c.create_line(x,ax.bottom,x,y,fill=color,width=width)
    _peaks(c,ax,spec)
    stats(("Peak bin","Peak amplitude","DC offset","Bin spacing","Nyquist"),
          (freq(spec.peak_hz),voltage(spec.peak_v),f"{spec.mean_v:.4f} V",
           freq(spec.bin_hz),freq(rec.rate/2)))
    message=f"FFT    ·    Bin {spec.peak_bin}" if spec.peak_bin is not None else "FFT    ·    DC only"
    info.configure(text=message if rec.hit else message+"    ·    No trigger",fg=TEAL if rec.hit else AMBER)
    return ax


def read_spectrum(c,ax,spec,pointer):
    if pointer is None or not ax.left<=pointer<=ax.right:
        return "Hover to inspect a frequency"
    k=round((pointer-ax.left)*ax.last/(ax.right-ax.left))
    amp=spec.amplitudes[k]
    x,y=ax.x(k),ax.y(amp)
    c.create_line(x,ax.top,x,ax.bottom,fill=MUTED,dash=(3,3),tags="cursor")
    c.create_oval(x-4,y-4,x+4,y+4,fill=LIGHT,outline=DARK,tags="cursor")
    if k==0:
        return "Bin 0    ·    DC removed"
    level=f"{db(amp):.2f} dB" if amp and ax.log else voltage(amp)
    if ax.log and not amp:
        level="−∞ dB"
    return f"Bin {k}    ·    {freq(k*spec.bin_hz)}    ·    {level}"
