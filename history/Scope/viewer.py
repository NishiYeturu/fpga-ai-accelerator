"""Native Tk viewer. All serial I/O is delegated to scope.Worker."""
from datetime import datetime
from pathlib import Path
from queue import Empty
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from acquisition import RATES, SOURCES, save_csv, window

BG, PANEL, RAISED, GRID = "#0b101a", "#141e2b", "#233246", "#263850"
SCOPE, BRIGHT, SUB, TEAL, AMBER = "#0a1422", "#f1f6ff", "#a1b5cc", "#53edd4", "#ffc676"
RATE_ITEMS = [f"{r/1000:.2f} kS/s" for r in RATES]
ZOOM = (400, 250, 100, 50, 20, 511)
VOLT = (.125, .100, .050, .020, .010)


def hz(v):
    return "—" if v is None else (f"{v/1000:.3f} kHz" if v>=1000 else f"{v:.2f} Hz")


def seconds(t):
    if t is None:
        return "—"
    return f"{t*1e3:.3g} ms" if abs(t)>=.001 else f"{t*1e6:.4g} µs"


def text(p, msg, n=14, color=BRIGHT, bold=False, bg=None, mono=False, **opts):
    return tk.Label(p, text=msg, font=("Consolas" if mono else "Segoe UI", -n,
                    "bold" if bold else "normal"), fg=color, bg=bg or p.cget("bg"),
                    anchor="w", padx=0, pady=0, bd=0, **opts)


def btn(p, msg, fn, accent=False):
    return tk.Button(p,text=msg,command=fn,cursor="hand2",font=("Segoe UI",-14,"bold"),
        bg=TEAL if accent else RAISED, fg=BG if accent else BRIGHT,
        activebackground="#89f7db" if accent else "#304764", activeforeground=BG if accent else BRIGHT,
        disabledforeground="#7890a7",relief="flat",padx=13,pady=8,bd=0,highlightthickness=0)


def frame(p, color=PANEL, **kwargs):
    return tk.Frame(p,bg=color,**kwargs)


class Scope:
    def __init__(self,root,worker):
        self.root, self.worker = root,worker
        root.configure(bg=BG)
        root.title("Signal scope   /   Basys 3")
        root.minsize(940,640)
        root.geometry(f"{min(1160,root.winfo_screenwidth()-50)}x{min(760,root.winfo_screenheight()-90)}")
        self.record = self.port = self.level = self.pointer = self.bounds = None
        self.running = self.single = True
        self.wait = self.switching = self.dead = False
        self.tag = self.shots = 0
        self.next_time = 0.
        self.last_src = 0
        style=ttk.Style(root)
        style.theme_use("clam")
        style.configure("TCombobox",fieldbackground=RAISED,background=RAISED,
            bordercolor=RAISED,lightcolor=RAISED,darkcolor=RAISED,arrowcolor=SUB,
            foreground=BRIGHT,padding=6,arrowsize=14)
        style.map("TCombobox",fieldbackground=[("readonly",RAISED)],foreground=[("readonly",BRIGHT)],
                  selectbackground=[("readonly",RAISED)],selectforeground=[("readonly",BRIGHT)],
                  background=[("active","#31445a")])
        root.option_add("*TCombobox*Listbox.background",RAISED)
        root.option_add("*TCombobox*Listbox.foreground",BRIGHT)
        root.option_add("*TCombobox*Listbox.font",("Segoe UI",-14))
        base=frame(root,BG)
        base.pack(fill="both",expand=True,padx=20,pady=15)
        bar=frame(base,BG)
        bar.pack(fill="x",pady=(0,16))
        logo=tk.Canvas(bar,width=42,height=36,bg=BG,bd=0,highlightthickness=0)
        logo.pack(side="left")
        logo.create_line(1,19,10,19,15,5,23,31,28,14,31,19,39,19,width=3,fill=TEAL,joinstyle="round")
        text(bar,"Signal scope",23,BRIGHT,True).pack(side="left",padx=(8,14))
        text(bar,"BASYS 3",12,SUB,True).pack(side="left",pady=(5,0))
        self.connect=btn(bar,"Connect FPGA",self.toggle_link,True)
        self.connect.pack(side="right")
        self.link=text(bar,"CPU preview",14,SUB,True)
        self.link.pack(side="right",padx=16)
        footer=frame(base,BG)
        footer.pack(side="bottom",fill="x",pady=(12,0))
        self.status=text(footer,"Digital test pattern   ·   Keep the analog input disconnected.",13,SUB)
        self.status.pack(side="left",fill="x",expand=True)
        text(footer,"512 samples   /   12 bit",13,SUB,mono=True).pack(side="right")
        right=frame(base,BG,width=244)
        right.pack(side="right",fill="y",padx=(14,0))
        right.pack_propagate(False)
        prediction=frame(right,padx=17,pady=13)
        prediction.pack(fill="x")
        text(prediction,"WAVEFORM MODEL",12,SUB,True).pack(fill="x")
        self.label=text(prediction,"—",29,TEAL,True)
        self.label.pack(fill="x",pady=(2,0))
        self.model_line=text(prediction,"Waiting for samples",13,SUB)
        self.model_line.pack(fill="x")
        controls=frame(right,padx=16,pady=13)
        controls.pack(fill="both",expand=True,pady=(12,0))
        def field(caption,values,initial,change):
            text(controls,caption,13,SUB,True).pack(fill="x",pady=(0,4))
            cb=ttk.Combobox(controls,values=values,state="readonly",font=("Segoe UI",-14))
            cb.current(initial)
            cb.pack(fill="x",pady=(0,6))
            cb.bind("<<ComboboxSelected>>",lambda _: (change(),cb.selection_clear(),root.focus_set()))
            return cb
        self.src=field("Input",["Demo  ·  "+s for s in SOURCES[1:]],0,self.input_changed)
        self.rate=field("Sample rate",RATE_ITEMS,1,self.changed)
        self.zoom=field("Time per division",self.times(),1,self.draw)
        self.volts=field("Voltage per division",[f"{v*1000:g} mV" for v in VOLT],0,self.draw)
        self.slope=field("Trigger edge",("Rising","Falling"),0,self.draw)
        self.auto=btn(controls,"Auto level",self.auto_level)
        self.auto.pack(fill="x",pady=(1,6))
        self.trigger=text(controls,"Click the plot to set a level.",12,SUB)
        self.trigger.pack(fill="x")
        left=frame(base,BG)
        left.pack(fill="both",expand=True)
        tools=frame(left,PANEL,padx=12,pady=10)
        tools.pack(fill="x")
        self.run_state=text(tools,"●  RUN",13,TEAL,True)
        self.run_state.pack(side="left",padx=(3,12))
        self.badge=text(tools,"DEMO",12,SUB,True)
        self.badge.pack(side="left")
        self.export_btn=btn(tools,"Export CSV",self.export)
        self.export_btn.pack(side="right")
        self.once=btn(tools,"Single",self.shot)
        self.once.pack(side="right",padx=8)
        self.run_btn=btn(tools,"Pause",self.pause)
        self.run_btn.pack(side="right")
        stats=frame(left,BG)
        stats.pack(side="bottom",fill="x",pady=(12,0))
        self.measurements=[]
        for col,h in enumerate(("Frequency","Period","Peak to peak","RMS incl. DC","Mean")):
            stats.columnconfigure(col,weight=1,uniform="read")
            cell=frame(stats,padx=10,pady=11)
            cell.grid(row=0,column=col,padx=(8 if col else 0,0),sticky="nsew")
            text(cell,h,12,SUB,True).pack(fill="x")
            item=text(cell,"—",17,BRIGHT,True,mono=True)
            item.pack(fill="x",pady=(4,0))
            self.measurements.append(item)
        row=frame(left,PANEL,padx=12,pady=8)
        row.pack(side="bottom",fill="x")
        self.info=text(row,"",13,TEAL,mono=True)
        self.info.pack(side="left")
        self.cursor=text(row,"Hover to measure",13,SUB,mono=True)
        self.cursor.pack(side="right")
        self.plot=tk.Canvas(left,bg=SCOPE,highlightthickness=0,bd=0,cursor="crosshair",
                           width=400,height=240)
        self.plot.pack(fill="both",expand=True)
        self.plot.bind("<Configure>",lambda _: self.draw())
        self.plot.bind("<Motion>",self.hover)
        self.plot.bind("<Leave>",lambda _:self.hover(None))
        self.plot.bind("<Button-1>",self.set_level)
        self.plot.bind("<B1-Motion>",self.set_level)
        self.plot.bind("<Double-Button-1>",lambda _:self.auto_level())
        root.bind("<space>",lambda _:self.pause())
        root.protocol("WM_DELETE_WINDOW",self.close)
        self.controls()
        root.after(15,self.poll)

    def times(self):
        return [seconds(n/10/RATES[self.rate.current()]) + ("  ·  Full" if n == 511 else "") for n in ZOOM]

    def controls(self):
        self.link.configure(text=("FPGA  ·  "+self.port if self.port else "CPU preview"),
                            fg=TEAL if self.port else SUB)
        self.connect.configure(text="Checking…" if self.switching else
                               ("Disconnect" if self.port else "Connect FPGA"),
                               state="disabled" if self.switching else "normal")
        self.run_btn.configure(text="Pause" if self.running else "Run")
        self.run_state.configure(text="●  RUN" if self.running else "Ⅱ  HOLD",
                                 fg=TEAL if self.running else AMBER)
        self.export_btn.configure(state="normal" if self.record else "disabled")
        self.src.configure(values=["Demo  ·  "+s for s in SOURCES[1:]]+
                           (["External  ·  XADC"] if self.port else []))
        if self.src.current()<0:
            self.src.current(0)
            self.last_src=0

    def status_line(self,s,warning=False):
        self.status.configure(text=s,fg=AMBER if warning else SUB)

    def toggle_link(self):
        if self.switching:
            return
        self.switching=True
        self.tag+=1
        self.record=None
        self.draw()
        self.controls()
        self.status_line("Checking the four test signals and all 40 model scores…" if not self.port
                         else "Releasing the serial port…")
        self.worker.send("disconnect" if self.port else "connect", self.tag)

    def pause(self):
        if self.switching:
            return
        self.tag+=1
        self.running=not self.running
        self.single=self.running or not self.record
        self.controls()

    def shot(self):
        self.tag+=1
        self.running=False
        self.single=True
        self.controls()

    def input_changed(self):
        if self.src.current()==4:
            if not messagebox.askokcancel("External XADC input",
                "This is a bare 0–1 V unipolar input without a protected probe front end.\n\n"
                "Leave the header unwired for the first test. Never connect mains, negative "
                "voltages, 3.3 V or 5 V signals directly. An unwired input can float.\n\n"
                "Switch to external capture?",parent=self.root,default="cancel"):
                self.src.current(self.last_src)
                return
        self.last_src=self.src.current()
        self.level=None
        self.changed()

    def changed(self):
        z=self.zoom.current()
        self.zoom.configure(values=self.times())
        self.zoom.current(z)
        self.tag+=1
        self.record=None
        self.single=True
        self.draw()
        self.controls()
        self.status_line("External input   ·   Nominal 0–1 V only. Check conditioning and aliasing." if self.last_src==4
                         else "Digital test pattern   ·   No external signal needed.",self.last_src==4)

    def auto_level(self):
        self.level=None
        self.draw()

    def export(self):
        rec=self.record
        if rec is None:
            return
        filename="scope_"+datetime.now().strftime("%Y%m%d_%H%M%S_%f")+".csv"
        path=filedialog.asksaveasfilename(parent=self.root,title="Save this capture as a new CSV",
            initialdir=str(Path(__file__).resolve().parent),initialfile=filename,
            defaultextension=".csv",filetypes=[("CSV",".csv")],confirmoverwrite=False)
        if path:
            try:
                save_csv(rec,path)
                self.status_line("Saved "+Path(path).name)
            except FileExistsError:
                messagebox.showwarning("File exists","Pick a new name to preserve the existing capture.")
            except OSError as e:
                messagebox.showerror("Export failed",str(e))

    def poll(self):
        if self.dead:
            return
        try:
            while True:
                cmd, tag, port, rec, err=self.worker.outbox.get_nowait()
                if cmd=="capture":
                    self.wait=False
                else:
                    self.switching=False
                if err:
                    if cmd=="capture" and self.switching:
                        continue
                    self.port=None
                    self.record=None
                    self.running=False
                    self.single=False
                    self.controls()
                    self.draw()
                    self.status_line("Stopped. Check the USB connection and scope bitstream.",True)
                    messagebox.showerror("Scope stopped",err,parent=self.root)
                elif cmd!="capture":
                    self.port=port
                    self.controls()
                    self.changed()
                    self.running=True
                    self.controls()
                    if port:
                        self.status_line("FPGA check passed   ·   2,048 test samples and 40 scores matched.")
                elif tag==self.tag:
                    self.record=rec
                    self.shots+=1
                    self.controls()
                    self.draw()
        except Empty:
            pass
        if not self.wait and not self.switching and (self.running or self.single) and time.monotonic()>=self.next_time:
            self.wait=True
            self.single=False
            self.next_time=time.monotonic()+.105
            self.worker.send("capture",self.tag,(self.src.current()+1)%5,self.rate.current())
        if not self.dead:
            self.root.after(18,self.poll)

    def close(self):
        self.dead=True
        self.worker.send("quit",self.tag)
        self.root.destroy()

    def draw(self):
        c,rec=self.plot,self.record
        w,h=c.winfo_width(),c.winfo_height()
        c.delete("all")
        self.bounds=None
        if not rec:
            for t in self.measurements+[self.label]:
                t.configure(text="—")
            self.badge.configure(text="")
            self.model_line.configure(text="Waiting for data")
            self.info.configure(text="")
            self.cursor.configure(text="")
            return
        if w<180 or h<120:
            return
        m=rec.metrics
        detail = "   ·   NEAR RAIL" if m.near_rail else (
            f"   ·   Scatter {m.scatter:.1%}" if m.scatter is not None else "")
        self.badge.configure(text=("XADC" if not rec.source else "DEMO")+detail,
                             fg=AMBER if m.near_rail or (m.scatter or 0)>.08 else SUB)
        self.label.configure(text=rec.label or "Unclassified",fg=TEAL if rec.label else AMBER)
        self.model_line.configure(text=m.issue or ("FPGA  ·  %s clocks"%rec.cycles if rec.cycles else "CPU  ·  integer model"))
        for lab,val in zip(self.measurements,[hz(m.freq),seconds(None if not m.freq else 1/m.freq),
                            f"{m.pp:.4f} V",f"{m.rms:.4f} V",f"{m.avg:.4f} V"]):
            lab.configure(text=val)
        n=ZOOM[self.zoom.current()]
        step=VOLT[self.volts.current()]
        low=max(0,min(1-8*step,m.avg-4*step))
        level=m.mid if self.level is None else self.level
        first,tr=window(rec.codes,n,level,bool(self.slope.current()))
        l,r,t,b=62,w-20,34,h-36
        dx,dy=(r-l)/10,(b-t)/8
        def x(i): return l+(i-first)*(r-l)/n
        def y(v): return b-(v-low)*(b-t)/(step*8)
        self.bounds=(l,r,t,b,first,n,low,step)
        f=("Consolas",-12)
        for i in range(11):
            xx=l+i*dx
            c.create_line(xx,t,xx,b,fill="#39506a" if i==5 else GRID)
            if i%2==0:
                c.create_text(xx,b+18,text=seconds((n*i/10)/rec.rate),fill=SUB,font=f,
                              anchor="e" if i==10 else "center")
        for i in range(9):
            yy=b-i*dy
            c.create_line(l,yy,r,yy,fill="#39506a" if i==4 else GRID)
            c.create_text(l-9,yy,text=f"{low+i*step:.3f}",fill=SUB,anchor="e",font=f)
        c.create_text(l-9,15,text="V",fill=SUB,font=f,anchor="e")
        for i in range(1,50):
            xx=l+i*dx/5
            c.create_line(xx,t+4*dy-3,xx,t+4*dy+3,fill="#49617a")
        if tr is not None:
            xt=x(tr)
            c.create_line(xt,t,xt,b,fill="#836b48",dash=(3,6))
            c.create_polygon(xt-6,t-10,xt+6,t-10,xt,t-2,fill=AMBER)
        yl=y(level/4096)
        if t<=yl<=b:
            c.create_line(l,yl,r,yl,fill="#947243",dash=(4,7))
            c.create_polygon(r+1,yl,r+10,yl-5,r+10,yl+5,fill=AMBER)
        self.trigger.configure(text=("Auto" if self.level is None else "Manual")+f"   ·   {level/4096:.3f} V",
                               fg=AMBER)
        # Clip segments to the displayed range instead of drawing false rail plateaus.
        runs=[]
        last=None
        for i in range(first,min(len(rec.codes)-1,first+n)):
            ya,yb=y(rec.codes[i]/4096),y(rec.codes[i+1]/4096)
            if (ya<t and yb<t) or (ya>b and yb>b):
                last=None
                continue
            yc,yd=[max(t,min(b,v)) for v in (ya,yb)]
            xa,xb=x(i),x(i+1)
            if ya!=yb:
                scale=(xb-xa)/(yb-ya)
                xa,xb=xa+(yc-ya)*scale,xb+(yd-yb)*scale
            if last is None or last!=(xa,yc):
                runs.append([xa,yc])
            runs[-1].extend([xb,yd])
            last=(xb,yd)
        for coords in runs:
            c.create_line(*coords,fill="#104642",width=4,joinstyle="round")
            c.create_line(*coords,fill=TEAL,width=2,joinstyle="round")
        self.info.configure(text=("TRIG" if tr is not None else "FREE")+f"   {rec.rate/1000:.2f} kS/s   #{self.shots:04d}")
        self.read_cursor()

    def hover(self,event):
        self.pointer=event.x if event else None
        self.read_cursor()

    def set_level(self,event):
        if self.bounds:
            l,r,t,b,first,n,low,step=self.bounds
            if l<=event.x<=r and t<=event.y<=b:
                self.level=4096*(low+8*step*(b-event.y)/(b-t))
                self.draw()

    def read_cursor(self):
        c=self.plot
        c.delete("cursor")
        self.cursor.configure(text="Hover to read   ·   Drag to trigger")
        if self.pointer is None or not self.bounds or not self.record:
            return
        l,r,t,b,first,n,low,step=self.bounds
        if not l<=self.pointer<=r:
            return
        k=min(len(self.record.codes)-1-first,round(n*(self.pointer-l)/(r-l)))
        v=self.record.codes[first+k]/4096
        xx=l+k*(r-l)/n
        yy=b-(v-low)*(b-t)/(8*step)
        c.create_line(xx,t,xx,b,fill=SUB,dash=(3,3),tags="cursor")
        if t<=yy<=b:
            c.create_oval(xx-4,yy-4,xx+4,yy+4,fill=BRIGHT,outline=SCOPE,tags="cursor")
        self.cursor.configure(text=f"{seconds(k/self.record.rate)}   ·   {v:.4f} V")


def launch(worker):
    root=tk.Tk()
    Scope(root,worker)
    root.mainloop()
