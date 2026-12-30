"""Controls and synchronized plots for the anomaly model."""
from math import ceil
from random import randrange
import tkinter as tk

from acquisition import RATES
from viewer import frame, text, btn, GRID, SUB, TEAL, AMBER, BRIGHT, PANEL, RAISED, SCOPE

SOURCES = ("Clean sine", "Spike", "Missing pulse", "Excess noise", "Clipping",
           "Timing shift", "Clean square", "External  ·  XADC")
HINTS = (
    "The cycles repeat consistently. Small differences can still be present.",
    "A short spike breaks the pattern. Look for a narrow peak in the cycle error.",
    "One expected high pulse is absent. The trace stays low during the shaded interval.",
    "Variation is spread across the capture. Look for a band of errors below.",
    "Flat peaks recur each cycle. Even a clipped signal can match its own median cycle.",
    "A pulse moved in time. The two error peaks show where its edges shifted.",
)


class FaultView:
    def __init__(self, scope, parent, field):
        self.ui = scope
        self.connected = False
        self.axes = None
        self.selected = 1
        self.blind = None
        pane = self.controls = frame(parent, padx=16, pady=12)
        self.source = field("Test signal", SOURCES[:-1], 1, self.choose, pane)
        self.opt = frame(pane)
        self.opt.pack(fill="x")
        self.var_group = frame(self.opt)
        self.var = field("Event position", [f"Cycle  {i}  of  8" for i in range(3,7)],
                         1, scope.changed, self.var_group)
        self.var_title = self.var_group.winfo_children()[0]
        self.ext_group = frame(self.opt)
        self.period = field("Expected samples / cycle",
            [f"{i}    ·    {RATES[1]/i:.1f} Hz" for i in range(32,97)],
            32,scope.changed,self.ext_group)
        self.note = text(self.opt,"",13,SUB,wraplength=208,justify="left")
        self.quiz = btn(pane,"Blind test",self.blind_test)
        self.quiz.configure(pady=5)
        self.quiz.pack(fill="x",pady=(4,5))
        self.hold=tk.BooleanVar(master=pane,value=False)
        self.check=tk.Checkbutton(pane,text="Hold on fault",variable=self.hold,
             activeforeground=BRIGHT,activebackground=PANEL,background=PANEL,foreground=BRIGHT,
             selectcolor=RAISED,font=("Segoe UI",-14),cursor="hand2",bd=0,anchor="w",
             padx=0,pady=3,highlightthickness=0)
        self.check.pack(fill="x")
        tk.Frame(pane,bg=GRID,height=1).pack(fill="x",pady=(10,10))
        text(pane,"Reading the trace",13,TEAL,True).pack(fill="x")
        self.explain=text(pane,"",13,SUB,justify="left",wraplength=205)
        self.explain.pack(fill="x",pady=(4,0))
        self.led=text(pane,"",13,BRIGHT,True)
        self.led.pack(fill="x",pady=(9,0))
        self.show_options()

    def set_connection(self, online):
        if online == self.connected:
            return
        self.connected = online
        self.source.configure(values=SOURCES if online else SOURCES[:-1])
        if self.selected == 7 and not online:
            self.selected=1
            self.show_options()
        if self.blind is None:
            self.source.current(self.selected)

    def choose(self):
        case=self.source.current()
        if case==7 and not self.ui.confirm_external():
            self.source.current(self.selected)
            return
        self.selected=case
        self.show_options()
        self.ui.changed()

    def show_options(self):
        for part in (self.ext_group,self.var_group,self.note):
            part.pack_forget()
        if self.blind is not None:
            self.note.configure(text="The input is hidden. Check the prediction, then reveal the test.")
            self.note.pack(fill="x",pady=4)
        elif self.selected == 7:
            self.ext_group.pack(fill="x")
        elif self.selected in (1,2,3,5):
            noise=self.selected==3
            self.var_title.configure(text="Noise pattern" if noise else "Event position")
            old=max(0,self.var.current())
            self.var.configure(values=[f"Pattern  {i+1}" if noise else f"Cycle  {i+3}  of  8"
                                       for i in range(4)])
            self.var.current(old)
            self.var_group.pack(fill="x")
        else:
            self.note.configure(text="This test repeats the same shape across all eight cycles.")
            self.note.pack(fill="x",pady=4)

    def blind_test(self):
        if self.blind is None:
            self.blind=(randrange(7),randrange(4))
            self.source.set("Hidden test")
            self.source.configure(state="disabled")
            self.quiz.configure(text="Reveal input")
            self.show_options()
            self.ui.changed()
        else:
            self.selected,variant=self.blind
            self.blind=None
            self.source.configure(state="readonly")
            self.source.current(self.selected)
            self.var.current(variant)
            self.quiz.configure(text="Blind test")
            self.show_options()
            self.status()
            self.ui.draw()

    def settings(self):
        if self.blind is not None:
            return (*self.blind,64)
        return self.selected, self.var.current(), self.period.current()+32

    def status(self):
        if self.settings()[0]==7:
            self.ui.status_line("External XADC   ·   Use a conditioned 0–1 V input and a known, stable cycle length.",True)
        elif self.blind is not None:
            self.ui.status_line("Blind test   ·   Only the samples and cycle length are used to build the model input.")
        elif self.ui.port:
            self.ui.status_line("FPGA demo   ·   The board generates and classifies the signal. No external input is used.")
        else:
            self.ui.status_line("CPU preview   ·   Connect the FPGA to run the test generator and neural network on the board.")

    def clear(self):
        self.axes=None
        self.led.configure(text="")
        self.explain.configure(text="Waiting for a capture.")

    def draw(self,d,w,h):
        ui=self.ui
        rec,p=d.record,d.profile
        c=ui.plot
        color=TEAL if d.label==0 else AMBER
        ui.title.configure(text="ANOMALY MODEL")
        ui.label.configure(text=d.name,fg=color)
        ui.model_line.configure(text=d.issue or (f"FPGA  ·  {d.cycles} clocks" if d.cycles
                                                 else "CPU  ·  integer model"),fg=SUB)
        self.explain.configure(text=HINTS[d.label] if d.label is not None else
                               "The median cycle is too weak. Check the input and expected cycle length.")
        self.led.configure(text=(f"Board LEDs    LD15 + LD{d.label}" if d.cycles else
                                 f"Expected LEDs    LD15 + LD{d.label}") if d.label is not None else "")
        ui.badge.configure(text="XADC  ·  EXPERIMENTAL" if not rec.source else
                           "BLIND TEST" if self.blind is not None else "INTERNAL TEST",fg=SUB)
        delta=d.residual_mv
        peak=max(abs(v) for v in delta)
        marked=sum(b-a for a,b in d.regions)
        ui.stats(("Cycle length","Peak to peak","RMS error","Max |error|","Marked"),
                 (f"{p.period} pts",f"{rec.metrics.pp:.3f} V", f"{d.rms_mv:.1f} mV",
                  f"{peak:.1f} mV",f"{marked} pts" if marked else "—"))
        if d.label in (1,2,5) and d.regions:
            a,b=d.regions[0]
            focus=f"Samples {a}–{b-1}" if len(d.regions)==1 else f"{len(d.regions)} intervals"
        elif d.label==4 and marked:
            focus="Flat peaks"
        elif d.label==3:
            focus="Distributed noise"
        else:
            focus="Check input" if d.issue else "512 samples"
        ui.info.configure(text=focus,fg=color)
        left,right,top=62,w-25,40
        split=int(.55*h)
        start,end=split+54,h-35
        span=max(50,100*ceil(peak/100))
        def x(i): return left+i*(right-left)/511
        def y(v): return split-v*(split-top)/4096
        def err(v): return (start+end)/2-v*(end-start)/(2*span)
        self.axes=(left,right,top,split,start,end,x,y,err)
        def label(xx,yy,msg,fg=SUB,anchor="e",bold=False):
            c.create_text(xx,yy,text=msg,fill=fg,anchor=anchor,
                          font=("Segoe UI",-12,"bold") if bold else ("Consolas",-12))
        label(left,19,"CAPTURE",TEAL,"w",True)
        label(right,19,f"{rec.rate/1000:.2f} kS/s   ·   {512/rec.rate*1000:.3f} ms")
        label(left,split+28,"CYCLE ERROR",AMBER if d.label else SUB,"w",True)
        label(right,split+28,"Sample − median at the same phase")
        for a,b in d.regions:
            l,r=x(max(0,a-.5)),x(min(511,b-.5))
            c.create_rectangle(l,top,r,split,fill="#372d27",outline="")
            if d.label!=4:
                c.create_rectangle(l,start,r,end,fill="#372d27",outline="")
        for i in range(0,513,64):
            i=min(511,i)
            for t,b in ((top,split),(start,end)):
                c.create_line(x(i),t,x(i),b,fill=GRID)
            label(x(i),end+18,str(i),anchor="center")
        label(left-9,end+18,"Index")
        for v in (0,1024,2048,3072,4096):
            c.create_line(left,y(v),right,y(v),fill=GRID)
            label(left-9,y(v),f"{v/4096:g} V")
        for v in (-span,0,span):
            c.create_line(left,err(v),right,err(v),fill=GRID if v else "#47617d")
            label(left-9,err(v),f"{v:+d} mV" if v else "0")
        def trace(values,scale,fg,width=2,a=0,b=512,**opts):
            points=[n for i in range(a,b) for n in (x(i),scale(values[i]))]
            if len(points)>=4:
                c.create_line(*points,fill=fg,width=width,joinstyle="round",**opts)
        if d.label in (1,2,3,5):
            trace([p.reference[i%p.period] for i in range(512)],y,"#a6b8cb",1,dash=(4,4))
        trace(rec.codes,y,TEAL)
        trace(delta,err,AMBER if d.label else TEAL)
        for a,b in d.regions:
            trace(rec.codes,y,AMBER,2,max(0,a-1),min(512,b+1))
        if d.label in (1,2,5) and marked:
            i=max(range(512),key=lambda i: abs(delta[i]))
            yy=err(delta[i])
            c.create_oval(x(i)-4,yy-4,x(i)+4,yy+4,fill=AMBER,outline=SCOPE)
            to_left=i>385 or (d.label==2 and i>125)
            label(x(i)+(-10 if to_left else 10),yy+(14 if delta[i]>0 else -14),
                  f"#{i}   {delta[i]:+.1f} mV",AMBER,"e" if to_left else "w")
        self.cursor()

    def cursor(self):
        ui=self.ui
        if not ui.record or not self.axes:
            return
        left,right,top,split,start,end,x,y,err=self.axes
        if ui.pointer is None or not left<=ui.pointer<=right:
            ui.cursor.configure(text="Hover to compare samples")
            return
        i=round(511*(ui.pointer-left)/(right-left))
        code=ui.record.record.codes[i]
        delta=ui.record.residual_mv[i]
        for t,b,yy in ((top,split,y(code)),(start,end,err(delta))):
            ui.plot.create_line(x(i),t,x(i),b,fill=SUB,dash=(3,3),tags="cursor")
            ui.plot.create_oval(x(i)-4,yy-4,x(i)+4,yy+4,fill=BRIGHT,outline=SCOPE,tags="cursor")
        ui.cursor.configure(text=f"#{i}   {code/4096:.4f} V   Δ {delta:+.1f} mV")
