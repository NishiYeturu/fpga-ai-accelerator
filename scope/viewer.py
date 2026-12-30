"""Native Tk viewer. All serial I/O is delegated to scope.Worker."""
from datetime import datetime
from pathlib import Path
from queue import Empty
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from acquisition import RATES, SOURCES, PRE, Trigger, save_csv, uart_bits
from spectrum import WINDOWS, analyze, save_spectrum
from spectrum_plot import draw_spectrum, read_spectrum
from diagnostics import save_diagnosis
INPUT_IDS = (6, 5, 1, 2, 3, 4, 0)
INPUT_NAMES = ("UART  ·  RX", "Demo  ·  Late pulse", *("Demo  ·  "+s for s in SOURCES[1:5]),
               "External  ·  XADC")
TEST_BYTES = (0x55, 0x41, 0xA5, 0x5A, 0x30, 0xF0, 0x0F, 0x00, 0xFF)
ANALOG_STATS = ("Frequency","Period","Peak to peak","RMS incl. DC","Mean")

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
        root.title("Signal scope   /   Basys 3   /   AI")
        root.minsize(940,640)
        root.geometry(f"{min(1160,root.winfo_screenwidth()-50)}x{min(760,root.winfo_screenheight()-90)}")
        self.record = self.port = self.drag = self.pointer = self.bounds = None
        self.level = 2048
        self.running = self.single = True
        self.wait = self.switching = self.dead = False
        self.tag = self.shots = 0
        self.next_time = 0.
        self.last_src = 2
        self.spectral = self.prefer_spectrum = True
        self.anomaly=False
        self.spec = self.spec_axes = None
        style=ttk.Style(root)
        style.theme_use("clam")
        style.configure("TCombobox",fieldbackground=RAISED,background=RAISED,
            bordercolor=RAISED,lightcolor=RAISED,darkcolor=RAISED,arrowcolor=SUB,
            foreground=BRIGHT,padding=4,arrowsize=14)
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
        modes=frame(bar,PANEL,padx=3,pady=3)
        modes.pack(side="left",padx=16)
        self.time_btn=btn(modes,"Waveform",lambda:self.set_view(False))
        self.fft_btn=btn(modes,"Spectrum",lambda:self.set_view(True))
        self.lab_btn=btn(modes,"Anomalies",self.set_lab)
        for mode in (self.time_btn,self.fft_btn,self.lab_btn):
            mode.configure(pady=5,padx=11)
            mode.pack(side="left")
        self.connect=btn(bar,"Connect FPGA",self.toggle_link,True)
        self.connect.pack(side="right")
        self.link=text(bar,"CPU preview",14,SUB,True)
        self.link.pack(side="right",padx=16)
        footer=frame(base,BG)
        footer.pack(side="bottom",fill="x",pady=(12,0))
        self.status=text(footer,"Digital test pattern   ·   Keep the analog input disconnected.",13,SUB)
        self.status.pack(side="left",fill="x",expand=True)
        text(footer,"512 samples",13,SUB,mono=True).pack(side="right")
        right=frame(base,BG,width=244)
        right.pack(side="right",fill="y",padx=(14,0))
        right.pack_propagate(False)
        prediction=frame(right,padx=17,pady=10)
        prediction.pack(fill="x")
        self.title=text(prediction,"UART DECODE",12,SUB,True)
        self.title.pack(fill="x")
        self.label=text(prediction,"—",29,TEAL,True)
        self.label.pack(fill="x",pady=(2,0))
        self.model_line=text(prediction,"Waiting for samples",13,SUB)
        self.model_line.pack(fill="x")
        controls=frame(right,padx=16,pady=10)
        controls.pack(fill="both",expand=True,pady=(12,0))
        def field(caption,values,initial,change,parent=controls):
            text(parent,caption,13,SUB,True).pack(fill="x",pady=(0,2))
            cb=ttk.Combobox(parent,values=values,state="readonly",font=("Segoe UI",-14))
            cb.current(initial)
            cb.pack(fill="x",pady=(0,5))
            cb.bind("<<ComboboxSelected>>",lambda _: (change(),cb.selection_clear(),root.focus_set()))
            return cb
        self.src=field("Input",INPUT_NAMES[:-1],self.last_src,self.input_changed)
        self.pre=field("Pre-trigger history",[f"{p*100//512}%   ·   {p} samples" for p in PRE],0,self.changed)
        self.logic=frame(controls)
        self.analog=frame(controls)
        self.byte=field("Send byte",[f"0x{v:02X}" + (f"   ·   {chr(v)}" if 32<=v<=126 else "")
                                     for v in TEST_BYTES],0,self.changed,self.logic)
        self.span=field("Time window",("16 µs   ·   One byte","51.1 µs   ·   Full"),0,self.draw,self.logic)
        text(self.logic,"Trigger",13,SUB,True).pack(fill="x",pady=(10,3))
        text(self.logic,"Falling edge   ·   Start bit",14,BRIGHT).pack(fill="x")
        text(self.logic,"8N1   /   LSB first",13,SUB,mono=True).pack(fill="x",pady=(4,14))
        tk.Frame(self.logic,bg=GRID,height=1).pack(fill="x")
        text(self.logic,"Reading the trace",13,TEAL,True).pack(fill="x",pady=(12,3))
        text(self.logic,"The dots mark the center of\neach bit. Read D0 to D7 from\nleft to right.",13,SUB,justify="left").pack(fill="x")
        self.rate=field("Sample rate",RATE_ITEMS,1,self.changed,self.analog)
        self.wave_fields=frame(self.analog)
        self.fft_fields=frame(self.analog)
        self.win=field("FFT window",tuple(WINDOWS),0,self.draw,self.fft_fields)
        self.range_box=field("Frequency span",self.spans(),0,self.draw,self.fft_fields)
        self.scale=field("Amplitude",("Linear   ·   V peak","dB   ·   ref 1 V peak"),0,self.draw,self.fft_fields)
        tk.Frame(self.fft_fields,bg=GRID,height=1).pack(fill="x",pady=(6,7))
        text(self.fft_fields,"512-point FFT on laptop",13,TEAL,True).pack(fill="x")
        text(self.fft_fields,"DC offset shown separately",13,SUB).pack(fill="x",pady=(2,0))
        self.zoom=field("Time per division",self.times(),1,self.draw,self.wave_fields)
        self.volts=field("Voltage per division",[f"{v*1000:g} mV" for v in VOLT],0,self.draw,self.wave_fields)
        self.slope=field("Trigger edge",("Rising","Falling"),0,self.changed,self.wave_fields)
        self.auto=btn(self.wave_fields,"Auto level",self.auto_level)
        self.auto.configure(pady=4)
        self.auto.pack(fill="x",pady=(1,3))
        self.trigger=text(self.wave_fields,"Click the plot to set a level.",12,SUB)
        self.trigger.pack(fill="x")
        from fault_view import FaultView
        self.controls_body=controls
        self.lab=FaultView(self,right,field)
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
        self.measurements,self.captions=[],[]
        for col,h in enumerate(ANALOG_STATS):
            stats.columnconfigure(col,weight=1,uniform="read")
            cell=frame(stats,padx=10,pady=11)
            cell.grid(row=0,column=col,padx=(8 if col else 0,0),sticky="nsew")
            caption=text(cell,h,12,SUB,True)
            caption.pack(fill="x")
            self.captions.append(caption)
            item=text(cell,"—",16,BRIGHT,True,mono=True)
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
        self.plot.bind("<ButtonRelease-1>",self.apply_level)
        self.plot.bind("<Double-Button-1>",lambda _:self.auto_level())
        root.bind("<space>",lambda _:self.pause())
        root.protocol("WM_DELETE_WINDOW",self.close)
        self.set_lab()
        root.after(15,self.poll)

    def spans(self):
        rate=RATES[self.rate.current()]
        return ("0–"+hz(rate/8)+"   ·   Zoom", "0–"+hz(rate/2)+"   ·   Full")

    def set_view(self,spectral):
        leaving=self.anomaly
        if leaving:
            self.anomaly=False
            self.lab.controls.pack_forget()
            self.controls_body.pack(fill="both",expand=True,pady=(12,0))
            self.lab_btn.configure(bg=PANEL,fg=SUB)
            if spectral and self.last_src==0:
                self.src.current(2)
                self.last_src=2
                self.level=2048
        elif self.last_src==0:
            return
        self.prefer_spectrum=spectral
        self.show_fields()
        if leaving:
            self.changed()
        else:
            self.draw()

    def set_lab(self):
        if self.anomaly:
            return
        self.anomaly=True
        self.spectral=False
        self.pointer=self.drag=None
        self.controls_body.pack_forget()
        self.lab.controls.pack(fill="both",expand=True,pady=(12,0))
        for button in (self.time_btn,self.fft_btn):
            button.configure(bg=PANEL,fg=SUB,state="normal")
        self.lab_btn.configure(bg="#16423f",fg=TEAL)
        self.title.configure(text="ANOMALY MODEL")
        self.export_btn.configure(text="Export CSV")
        self.changed()

    def show_fields(self):
        self.drag=self.pointer=None
        self.spectral=self.prefer_spectrum and self.last_src!=0
        for p in (self.logic,self.analog,self.wave_fields,self.fft_fields):
            p.pack_forget()
        if self.last_src==0:
            self.logic.pack(fill="x")
        else:
            self.analog.pack(fill="x")
            (self.fft_fields if self.spectral else self.wave_fields).pack(fill="x")
        for button,active in ((self.time_btn,not self.spectral),(self.fft_btn,self.spectral)):
            button.configure(bg="#16423f" if active else PANEL,fg=TEAL if active else SUB)
        self.fft_btn.configure(state="normal" if self.last_src else "disabled")
        self.view_btn=self.time_btn if self.spectral else self.fft_btn
        self.export_btn.configure(text="Export FFT" if self.spectral else "Export CSV")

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
        self.src.configure(values=INPUT_NAMES if self.port else INPUT_NAMES[:-1])
        self.lab.set_connection(bool(self.port))
        if self.src.current()<0:
            self.src.current(2)
            self.last_src=2
            self.level=2048
            if not self.anomaly:
                self.show_fields()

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
        self.status_line("Checking board captures, both AI models, trigger memory, UART and FFT…" if not self.port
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

    def confirm_external(self):
        return messagebox.askokcancel("External XADC input",
                "This is a bare 0–1 V unipolar input without a protected probe front end.\n\n"
                "Leave the header unwired for the first test. Never connect mains, negative "
                "voltages, 3.3 V or 5 V signals directly. An unwired input can float.\n\n"
                "Switch to external capture?",parent=self.root,default="cancel")

    def input_changed(self):
        if self.src.current()==6 and not self.confirm_external():
            self.src.current(self.last_src)
            return
        self.last_src=self.src.current()
        self.level=2048
        self.slope.current(0)
        self.volts.current(0)
        self.zoom.current(2 if self.last_src==1 else 1)
        self.show_fields()
        self.changed()

    def changed(self):
        self.drag=None
        span=self.range_box.current()
        self.range_box.configure(values=self.spans())
        self.range_box.current(span)
        z=self.zoom.current()
        self.zoom.configure(values=self.times())
        self.zoom.current(z)
        self.tag+=1
        self.record=None
        self.single=True
        self.draw()
        self.controls()
        if self.anomaly:
            self.lab.status()
        elif self.last_src==6:
            self.status_line("External input   ·   Nominal 0–1 V only. Check conditioning and aliasing.",True)
        elif not self.port:
            self.status_line("Simulated samples   ·   Connect the FPGA to capture the board’s signals.")
        elif self.last_src==0:
            self.status_line("Live UART RX   ·   The FPGA samples the serial line from your laptop.")
        else:
            self.status_line("Internal FPGA test signal   ·   The analog input is unused.")

    def auto_level(self):
        if self.last_src and not self.spectral and not self.anomaly:
            self.level=round(self.record.metrics.mid) if self.record and self.record.metrics else 2048
            self.changed()

    def export(self):
        rec=self.record
        if rec is None:
            return
        # A file dialog can pump the Tk event loop while new records arrive.
        # Hold the exact record and transform visible when the user clicked.
        spec=self.spec if self.spectral else None
        anomaly=self.anomaly
        filename=("diagnosis_" if anomaly else "spectrum_" if spec else "scope_")+datetime.now().strftime("%Y%m%d_%H%M%S_%f")+".csv"
        path=filedialog.asksaveasfilename(parent=self.root,title="Save this capture as a new CSV",
            initialdir=str(Path(__file__).resolve().parent),initialfile=filename,
            defaultextension=".csv",filetypes=[("CSV",".csv")],confirmoverwrite=False)
        if path:
            try:
                if anomaly:
                    save_diagnosis(rec,path)
                elif spec is not None:
                    save_spectrum(rec,spec,path)
                else:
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
                frame_ready=cmd in ("capture","diagnose")
                if frame_ready:
                    self.wait=False
                else:
                    self.switching=False
                if err:
                    if frame_ready and self.switching:
                        continue
                    self.port=None
                    self.record=None
                    self.running=False
                    self.single=False
                    self.controls()
                    self.draw()
                    self.status_line("Capture stopped   ·   Click Run for preview or Connect FPGA to retry.",True)
                    messagebox.showerror("Scope stopped",err,parent=self.root)
                elif not frame_ready:
                    self.port=port
                    self.controls()
                    self.changed()
                    self.running=True
                    self.controls()
                    if port:
                        self.status_line("Board checks passed   ·   7 anomaly tests, waveform model, trigger, UART and FFT.")
                elif tag==self.tag:
                    self.record=rec
                    self.shots+=1
                    if self.anomaly and self.lab.hold.get() and rec.label:
                        self.running=False
                    self.controls()
                    self.draw()
        except Empty:
            pass
        if (not self.wait and not self.switching and self.drag is None
                and (self.running or self.single) and time.monotonic()>=self.next_time):
            self.wait=True
            self.single=False
            self.next_time=time.monotonic()+.105
            if self.anomaly:
                self.worker.send("diagnose",self.tag,*self.lab.settings())
            else:
                source=INPUT_IDS[self.last_src]
                digital=source==6
                cfg=Trigger(2048 if digital else self.level, digital or bool(self.slope.current()),
                            PRE[self.pre.current()], TEST_BYTES[self.byte.current()])
                self.worker.send("capture",self.tag,source,0 if digital else self.rate.current(),cfg)
        if not self.dead:
            self.root.after(18,self.poll)

    def close(self):
        self.dead=True
        self.worker.send("quit",self.tag)
        self.root.destroy()

    def stats(self, names, values):
        for caption,item,name,value in zip(self.captions,self.measurements,names,values):
            caption.configure(text=name)
            item.configure(text=value)

    def draw_logic(self, rec, w, h):
        c=self.plot
        tr,decoded,sent=rec.trigger_index,rec.decoded,rec.trigger.byte
        match=decoded==sent
        color=TEAL if match else AMBER
        value=f"0x{decoded:02X}" if decoded is not None else "—"
        status=("Timeout" if tr is None else "Framing error") if decoded is None else (
                "Match" if match else "Mismatch")
        ascii_label=f"ASCII   {chr(decoded)}" if decoded is not None and 32<=decoded<=126 else "8N1"
        self.title.configure(text="UART DECODE")
        self.label.configure(text=value,fg=color)
        self.model_line.configure(text=ascii_label+"    ·    "+status,fg=color if not match else SUB)
        source="FPGA capture" if self.port else "Simulation"
        self.badge.configure(text="UART RX   ·   "+(source if match else status),
                             fg=SUB if match else AMBER)
        self.stats(("Sent", "Decoded", "Sample rate", "Samples / bit", "Baud rate"),
                   (f"0x{sent:02X}", value, "10 MS/s", "10", "1 Mbaud"))
        full=self.span.current() or tr is None
        n=511 if full else 160
        first=0 if full else min(511-n,tr-30)
        l,r,t,b=48,w-23,68,h-47
        def x(i): return l+(i-first)*(r-l)/n
        def y(code): return t+(b-t)*(.22 if code else .78)
        font=("Consolas",-12)
        self.bounds=(l,r,t,b,first,n,None,None)
        if tr is not None:
            # Divide the measured line into ten cells at the known baud rate.
            bits=uart_bits(rec.codes,tr)
            names=("Start",*(f"D{i}" for i in range(8)),"Stop")
            for i,bit in enumerate(bits):
                a=x(tr+10*i)
                z=x(tr+10*i+10)
                centre=(a+z)/2
                end=i in (0,9)
                c.create_rectangle(a,t,z,b,fill="#242433" if end else
                                   ("#112839" if i%2 else "#0c1e30"),outline="")
                c.create_line(a,t,a,b,fill=GRID)
                if not full:
                    fg=AMBER if end else SUB
                    c.create_text(centre,t-43,text=names[i],fill=fg,font=("Segoe UI",-11,"bold"))
                    c.create_text(centre,t-19,text=bit,fill=AMBER if end else BRIGHT,
                                  font=("Consolas",-17,"bold"))
            if full:
                c.create_text(x(tr+50),t-22,text="8N1    /    "+value,font=("Consolas",-14,"bold"),
                              fill=color)
            c.create_line(x(tr+100),t,x(tr+100),b,fill=GRID)
        for code in (0,1):
            yy=y(code)
            c.create_line(l,yy,r,yy,fill="#354960",dash=(3,5))
            c.create_text(l-16,yy,text=code,fill=BRIGHT,font=("Consolas",-15,"bold"))
        for yy in (t,b):
            c.create_line(l,yy,r,yy,fill=GRID)
        origin=tr if tr is not None else 0
        spacing=80 if full else 20
        for tick in range(-((origin-first)//spacing)*spacing,n+first-origin+1,spacing):
            xx=x(origin+tick)
            if tick==0 and tr is not None:
                c.create_line(xx,t,xx,b+6,fill=AMBER,dash=(5,5))
                c.create_polygon(xx-5,t-8,xx+5,t-8,xx,t,fill=AMBER)
            else:
                c.create_line(xx,t,xx,b,fill=GRID)
            c.create_text(xx,b+21,text=f"{tick/10:g} µs",
                          fill=AMBER if tick==0 and tr is not None else SUB,font=font)
        # Hold the logic value to the next sample. Interpolating would imply a voltage.
        path=[l,y(rec.codes[first])]
        for i in range(first+1,first+n+1):
            if rec.codes[i]!=rec.codes[i-1]:
                path.extend((x(i),y(rec.codes[i-1]),x(i),y(rec.codes[i])))
        path.extend((r,y(rec.codes[first+n])))
        c.create_line(*path,fill="#104642",width=5,joinstyle="round")
        c.create_line(*path,fill=TEAL,width=2,joinstyle="round")
        if tr is not None:
            for i in range(10):
                k=tr+5+10*i
                xx,yy=x(k),y(rec.codes[k])
                rad=3 if full else 5
                c.create_oval(xx-rad,yy-rad,xx+rad,yy+rad,fill=AMBER if i in (0,9) else BRIGHT,
                              outline=SCOPE,width=1)
        self.info.configure(text=(f"TRIG   ↓   #{tr}   ·   {tr/10:g} µs history" if rec.hit else
                                  "TIMEOUT   ·   No start edge"),fg=color)
        self.read_cursor()

    def draw(self):
        c,rec=self.plot,self.record
        w,h=c.winfo_width(),c.winfo_height()
        c.delete("all")
        self.bounds=None
        self.spec=self.spec_axes=None
        if not rec:
            if self.anomaly:
                self.lab.clear()
            for t in self.measurements+[self.label]:
                t.configure(text="—")
            self.badge.configure(text="")
            self.model_line.configure(text="Waiting for data")
            self.info.configure(text="")
            self.cursor.configure(text="")
            return
        if w<180 or h<120:
            return
        if self.anomaly:
            self.lab.draw(rec,w,h)
            return
        if rec.source==6:
            self.draw_logic(rec,w,h)
            return
        self.title.configure(text="WAVEFORM MODEL")
        self.model_line.configure(fg=SUB)
        m=rec.metrics
        detail = "   ·   NEAR RAIL" if m.near_rail else (
            f"   ·   Scatter {m.scatter:.1%}" if m.scatter is not None else "")
        self.badge.configure(text=("XADC" if not rec.source else "DEMO")+detail,
                             fg=AMBER if m.near_rail or (m.scatter or 0)>.08 else SUB)
        self.label.configure(text=rec.label or "Unclassified",fg=TEAL if rec.label else AMBER)
        self.model_line.configure(text=m.issue or ("FPGA  ·  %s clocks"%rec.cycles if rec.cycles else "CPU  ·  integer model"))
        if rec.source==5:
            width=sum(v>=2048 for v in rec.codes)
            self.title.configure(text="PULSE WIDTH")
            self.label.configure(text=seconds(width/rec.rate),fg=TEAL)
            self.model_line.configure(text=f"{width} samples high   ·   One pulse")
            self.stats(("Low","High","Peak to peak","RMS incl. DC","Mean"),
                       (f"{min(rec.codes)/4096:.3f} V", f"{max(rec.codes)/4096:.3f} V",
                        f"{m.pp:.4f} V",f"{m.rms:.4f} V",f"{m.avg:.4f} V"))
        else:
            self.stats(ANALOG_STATS,(hz(m.freq),seconds(None if not m.freq else 1/m.freq),
                       f"{m.pp:.4f} V",f"{m.rms:.4f} V",f"{m.avg:.4f} V"))
        if not rec.hit:
            self.badge.configure(text="TIMEOUT   ·   No trigger",fg=AMBER)
        if self.spectral:
            self.spec=analyze(rec.codes, rec.rate, self.win.get())
            self.spec_axes=draw_spectrum(c,rec,self.spec,w,h,self.range_box.current(),
                                         self.scale.current(),self.stats,self.info)
            self.read_cursor()
            return
        n=ZOOM[self.zoom.current()]
        step=VOLT[self.volts.current()]
        low=max(0,min(1-8*step,m.avg-4*step))
        level=rec.trigger.level if self.drag is None else self.drag
        tr=rec.trigger_index
        if tr is None:
            # Keep the isolated pulse visible even if the chosen threshold missed it.
            # The time axis still refers to the oldest sample, with no trigger marker.
            center=rec.codes.index(max(rec.codes))+6 if rec.source==5 else 256
            first=max(0,min(511-n,center-n//2))
        else:
            first=min(511-n,max(0,tr-round(n*tr/512)))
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
                c.create_text(xx,b+18,text=seconds((first+n*i/10-(tr or 0))/rec.rate),fill=SUB,font=f,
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
            c.create_text(xt,12,text="0 µs",fill=AMBER,font=f)
        yl=y(level/4096)
        if t<=yl<=b:
            c.create_line(l,yl,r,yl,fill="#947243",dash=(4,7))
            c.create_polygon(r+1,yl,r+10,yl-5,r+10,yl+5,fill=AMBER)
        self.trigger.configure(text=f"Threshold   ·   {level/4096:.3f} V",fg=AMBER)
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
        state=f"TRIG   #{tr}" if rec.hit else "TIMEOUT"
        self.info.configure(text=state+f"   {rec.rate/1000:.2f} kS/s",fg=TEAL if rec.hit else AMBER)
        self.read_cursor()

    def hover(self,event):
        self.pointer=event.x if event and (not self.spec_axes or
                    self.spec_axes.top<=event.y<=self.spec_axes.bottom) else None
        self.read_cursor()

    def set_level(self,event):
        if self.bounds and self.last_src and not self.spectral and not self.anomaly:
            l,r,t,b,first,n,low,step=self.bounds
            if l<=event.x<=r and t<=event.y<=b:
                self.drag=max(0,min(4095,round(4096*(low+8*step*(b-event.y)/(b-t)))))
                self.draw()

    def apply_level(self,event):
        if self.drag is not None:
            self.level=self.drag
            self.changed()

    def read_cursor(self):
        c=self.plot
        c.delete("cursor")
        if self.anomaly:
            self.lab.cursor()
            return
        if self.spec_axes:
            self.cursor.configure(text=read_spectrum(c,self.spec_axes,self.spec,self.pointer))
            return
        self.cursor.configure(text="Hover to read logic" if not self.last_src else
                              "Hover to read   ·   Drag to trigger")
        if self.pointer is None or not self.bounds or not self.record:
            return
        l,r,t,b,first,n,low,step=self.bounds
        if not l<=self.pointer<=r:
            return
        k=min(len(self.record.codes)-1-first,round(n*(self.pointer-l)/(r-l)))
        v=self.record.codes[first+k]/4096
        xx=l+k*(r-l)/n
        if self.record.source==6:
            yy=t+(b-t)*(.22 if v else .78)
            value="Logic "+str(int(bool(v)))
        else:
            yy=b-(v-low)*(b-t)/(8*step)
            value=f"{v:.4f} V"
        c.create_line(xx,t,xx,b,fill=SUB,dash=(3,3),tags="cursor")
        if t<=yy<=b:
            c.create_oval(xx-4,yy-4,xx+4,yy+4,fill=BRIGHT,outline=SCOPE,tags="cursor")
        delta=first+k-(self.record.trigger_index or 0)
        self.cursor.configure(text=f"{seconds(delta/self.record.rate)}   ·   {value}")


def launch(worker):
    root=tk.Tk()
    Scope(root,worker)
    root.mainloop()
