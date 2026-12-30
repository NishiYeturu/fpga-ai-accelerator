"""Offscreen Tk regression for ScopeAI. No real serial connection or dialogs."""
from contextlib import contextmanager, ExitStack
import csv
import math
from pathlib import Path
import struct
import sys
import tempfile
import time
import tkinter as tk
from tkinter import filedialog, messagebox
import traceback
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.modules['windows_uart'] = None
import scope
from test_scope import simulate, reply
from viewer import Scope

adc = "ramp"
events = []


def fake_link(req, n):
    answer = simulate(req, n)
    if req[:2]==bytes([0xC5,0]) and adc in ("flat_cycle","stable_cycle"):
        samples=[1780]*512 if adc=="flat_cycle" else [2048+round(1100*math.sin(math.tau*i/55)) for i in range(512)]
        return reply(answer[:3]+struct.pack("<512H", *samples))
    if adc == "bad" and req[0]==0xC6:
        return answer[:-1]+bytes([answer[-1]^1])
    if req[:2] == bytes([0xC6, 0]) and adc != "ramp":
        samples = [1280]*512 if adc == "flat" else [
            2048 + round(512*math.sin(math.tau*120*i/512)) for i in range(512)]
        return reply(answer[:7] + b"\x00" + struct.pack("<512H", *samples))
    return answer


@contextmanager
def fake_open(_):
    events.append("open")
    try:
        yield "SIMTEST", fake_link
    finally:
        events.append("close")


def wait(until=lambda: True, timeout=2.0, minimum=0.035):
    start = time.monotonic()
    while True:
        root.update()
        if errors:
            raise RuntimeError(errors)
        elapsed = time.monotonic() - start
        if elapsed >= minimum and until():
            return
        if elapsed > timeout:
            raise TimeoutError((ui.src.current(),ui.last_src,ui.tag,ui.running,ui.wait,
                                ui.switching,getattr(ui.record,"source",None),ui.status["text"]))
        time.sleep(.006)


def choose(cb, idx):
    cb.current(idx)
    cb.event_generate("<<ComboboxSelected>>")
    wait(lambda: ui.record is not None and not ui.switching)


def select_view(spectrum):
    if ui.spectral != spectrum:
        ui.view_btn.invoke()
        wait(lambda: ui.record is not None)
    assert ui.spectral == spectrum
    if spectrum:
        assert ui.spec is not None
        for cb in (ui.win,ui.scale,ui.range_box):
            assert cb.winfo_ismapped(), (cb, "not mapped")


def hover():
    c = ui.plot
    if ui.spectral:
        ax=ui.spec_axes
        k=ui.spec.peak_bin or 0
        if k>ax.last:
            k=ax.last
        x,y=round(ax.x(k)),round((ax.top+ax.bottom)/2)
    else:
        x,y=c.winfo_width()//2,c.winfo_height()//2
    c.event_generate("<Motion>", x=x, y=y)
    wait()
    assert ui.cursor["text"]
    if ui.spectral:
        assert f"Bin {k} " in ui.cursor["text"],ui.cursor["text"]
        assert c.find_withtag("cursor")
    c.event_generate("<Leave>")
    wait()
    assert not c.find_withtag("cursor")


def check_export():
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"trace.csv"
        with patch.object(filedialog,"asksaveasfilename",return_value=str(path)):
            ui.export_btn.invoke()
            with path.open("r",encoding="utf-8-sig",newline="") as f:
                reader=csv.DictReader(f)
                rows=list(reader)
            if ui.anomaly:
                d=ui.record
                assert len(rows)==512
                assert [int(r["code"]) for r in rows]==d.record.codes
                assert [float(r["residual_mv"]) for r in rows]==list(d.residual_mv)
                assert all(r["prediction"]==d.name for r in rows)
                assert [int(r["marked"]) for r in rows]==[
                    int(any(a<=i<b for a,b in d.regions)) for i in range(512)]
                assert all(r["inference_clocks"]==str(d.cycles or "") for r in rows)
                assert rows[0]["score_spike"]==(str(d.scores[1]) if d.scores else "")
            elif ui.spectral:
                assert reader.fieldnames[:3] == ["bin","frequency_hz","amplitude_v_peak"],reader.fieldnames
                assert len(rows)==257
                for i,row in enumerate(rows):
                    assert int(row["bin"])==i
                    assert math.isclose(float(row["frequency_hz"]),i*ui.record.rate/512,abs_tol=1e-7)
                    assert math.isclose(float(row["amplitude_v_peak"]),ui.spec.amplitudes[i],abs_tol=1e-8)
                    assert row['fft_backend']=="CPU" and row['acquisition']==ui.record.backend
                    assert row['window']==ui.spec.window
                    assert int(row['fft_points'])==512
                    assert math.isclose(float(row["mean_v"]),sum(ui.record.codes)/(4096*512))
                    assert math.isclose(float(row['sample_rate_hz']),ui.record.rate)
                    if ui.spec.amplitudes[i]:
                        assert math.isclose(float(row['db_re_1_v_peak']),20*math.log10(ui.spec.amplitudes[i]))
                    else:
                        assert not row['db_re_1_v_peak']
            else:
                assert len(rows)==512
                assert [int(row['code_12bit']) for row in rows]==ui.record.codes
            original=path.read_bytes()
            with patch.object(messagebox, "showwarning") as warning:
                ui.export_btn.invoke()
                assert warning.called and path.read_bytes()==original


def exercise():
    global adc
    wait(lambda: ui.record is not None)
    assert ui.anomaly and ui.record.label==1 and ui.record.regions==((232,235),)
    ui.lab.check.invoke()
    wait(lambda: not ui.running and not ui.wait)
    check_export()
    for case in (0,6,1,2,3,4,5):
        choose(ui.lab.source,case)
        assert ui.record.label==case%6 and ui.label["text"]==ui.record.name
        if case in (1,2,3,5):
            choose(ui.lab.var,3)
            assert ui.record.variation==3
        hover()
    with patch("fault_view.randrange",side_effect=[2,1]):
        ui.lab.quiz.invoke()
        wait(lambda: ui.record is not None)
        assert ui.record.label==2 and ui.lab.source.get()=="Hidden test"
        held=ui.record
        ui.lab.quiz.invoke()
        wait()
        assert ui.lab.source.current()==2 and ui.record is held
    ui.lab.check.invoke()
    ui.run_btn.invoke()
    ui.fft_btn.invoke()
    ui.lab_btn.invoke()
    ui.fft_btn.invoke()
    wait(lambda: ui.record is not None and ui.spectral)
    print("All anomaly inputs, blind reveal, hold, rapid view changes and CSV passed",flush=True)
    assert ui.src.current()==2 and ui.spectral
    assert ui.running and ui.record.source==1 and not ui.port
    ui.run_btn.invoke()
    wait(lambda: not ui.running and not ui.wait)
    select_view(True)
    held = ui.record
    assert ui.spec.peak_bin==8 and math.isclose(ui.spec.peak_hz,ui.record.rate/64)
    assert abs(ui.spec.peak_v-1200/4096)<1e-4
    print("Preview sine",ui.spec.peak_bin,ui.spec.peak_hz,ui.spec.peak_v,flush=True)
    check_export()
    for w in range(2):
        choose(ui.win,w)
        assert ui.spec.window == ("Rectangular", "Hann")[w]
        for logarithmic in range(2):
            choose(ui.scale,logarithmic)
            for full in range(2):
                choose(ui.range_box,full)
                assert ui.record is held and not ui.running
                assert ui.spec.peak_bin==8
                assert ui.spec_axes.last==(256 if full else 64)
                assert ui.spec_axes.log==bool(logarithmic)
                hover()
    check_export()
    select_view(False)
    assert ui.record is held and not ui.running
    assert ui.label['text']=="Sine"
    check_export()
    hover()
    select_view(True)
    assert ui.record is held
    print("Pause, view switch, all 8 window-scale-range combinations and CSV checks passed",flush=True)
    choose(ui.win,0)
    choose(ui.range_box,0)
    choose(ui.scale,0)
    for idx in (3,4,5,2):
        choose(ui.src,idx)
        assert ui.record.source==idx-1 and ui.spectral
        assert ui.spec.peak_bin==8
        if idx==3:
            assert .33 < ui.spec.amplitudes[24]/ui.spec.peak_v < .34
        print("Preview",idx,ui.record.label,ui.spec.peak_hz,flush=True)
    for i in (4,3,2,0,1):
        choose(ui.rate,i)
        assert ui.spec.peak_bin==8 and ui.record.rate_id==i
        assert math.isclose(ui.spec.peak_hz,ui.record.rate/64)
    root.geometry("940x640+7000+4000")
    wait()
    for widget in (ui.win,ui.scale,ui.range_box,ui.connect,ui.view_btn,ui.export_btn,ui.once,ui.run_btn):
        assert widget.winfo_ismapped(),(widget, "hidden at minimum size")
        assert widget.winfo_rooty()-root.winfo_rooty()+widget.winfo_height()<=root.winfo_height(),widget
    choose(ui.src,1)
    select_view(True)
    assert ui.record.source==5
    select_view(False)
    assert sum(code>=2048 for code in ui.record.codes)==12
    choose(ui.pre,1)
    choose(ui.slope,1)
    assert ui.record.trigger_index==256 and ui.record.codes.index(3072)==244
    select_view(True)
    choose(ui.src,0)
    assert not ui.spectral and ui.record.decoded==0x55
    ui.view_btn.invoke()
    wait()
    assert not ui.spectral
    choose(ui.byte,1)
    choose(ui.span,1)
    assert ui.record.decoded==0x41
    hover()
    check_export()
    print("All rates, four wave shapes, pulse, min size and UART controls passed",flush=True)
    choose(ui.src,3)
    select_view(True)
    ui.connect.invoke()
    wait(lambda: ui.port=="SIMTEST" and ui.record is not None)
    assert ui.spectral and ui.spec.peak_bin==8
    assert ui.record.cycles==1656
    ui.once.invoke()
    wait(lambda: not (ui.wait or ui.single or ui.running))
    with patch.object(messagebox, "askokcancel", return_value=False):
        choose(ui.src,6)
        assert ui.src.current()==3 and ui.record.source==2
    choose(ui.src,6)
    assert ui.record.source==0 and not ui.record.hit and ui.spectral
    ui.lab_btn.invoke()
    wait(lambda: ui.record is not None)
    assert ui.record.cycles==1656 and ui.record.record.backend=="FPGA SIMTEST"
    check_export()
    with patch.object(messagebox,"askokcancel",return_value=False):
        choose(ui.lab.source,7)
        assert ui.lab.source.current()==2
    adc="flat_cycle"
    choose(ui.lab.source,7)
    assert ui.record.issue and ui.record.label is None
    check_export()
    adc="stable_cycle"
    choose(ui.lab.period,55-32)
    assert ui.record.profile.period==55 and ui.record.label==0
    check_export()
    adc="ramp"
    ui.fft_btn.invoke()
    wait(lambda: ui.record is not None)
    assert ui.record.source==0 and ui.spectral
    print("Mock FPGA anomaly inference, external prompt, flat input and 55-sample sine passed",flush=True)
    for adc in ("flat","tone"):
        prev=ui.shots
        ui.once.invoke()
        wait(lambda: ui.shots>prev)
        assert not ui.running and ui.spec.peak_bin==(None if adc=="flat" else 120)
        labels = [ui.plot.itemcget(it, 'text') for it in ui.plot.find_all()
                  if ui.plot.type(it)=="text"]
        assert any(("Constant input" if adc=="flat" else "Peak outside view") in s for s in labels),labels
        choose(ui.scale,1)
        hover()
        choose(ui.range_box,1)
        hover()
        check_export()
        choose(ui.range_box,0)
        choose(ui.scale,0)
    ui.connect.invoke()
    wait(lambda: not ui.port and ui.record is not None and not ui.switching)
    assert ui.src.current()!=6 and ui.record.source!=0
    assert events==['open','close']
    print("Mock FPGA, synthetic ADC ramp, DC and upper-band tone passed",flush=True)
    # Rapidly change inputs while acquisition is in progress. Only the latest
    # source should be rendered. The spectrum must never be shown over UART.
    for idx in (3,1,5,0,3,2):
        ui.src.current(idx)
        ui.src.event_generate("<<ComboboxSelected>>")
    wait(lambda: ui.record and ui.record.source==1)
    select_view(True)
    assert ui.spec.peak_bin==8 and ui.src.current()==2
    print("Rapid control changes passed",flush=True)
    ui.connect.invoke()
    wait(lambda: ui.port=="SIMTEST" and ui.record is not None)
    with patch.object(messagebox,"showerror") as err:
        adc="bad"
        wait(lambda: err.called)
    assert not ui.port and not ui.running and ui.record is None
    assert str(ui.export_btn['state'])=="disabled"
    assert events==['open','close','open','close']
    adc="ramp"
    ui.once.invoke()
    wait(lambda: ui.record is not None)
    assert ui.record.backend=='CPU preview' and not ui.port
    print("Bad checksum cleared the failed capture, then preview recovered",flush=True)


def unexpected(*args,**kwargs):
    errors.append(("Unexpected dialog",args,kwargs))
    return False


if __name__=="__main__":
    errors=[]
    with ExitStack() as stack:
        stack.enter_context(patch.object(scope,"open_board",fake_open))
        for name in ("showerror","showinfo","showwarning"):
            stack.enter_context(patch.object(messagebox,name,unexpected))
        stack.enter_context(patch.object(messagebox,"askokcancel",return_value=True))
        stack.enter_context(patch.object(filedialog,"asksaveasfilename",unexpected))
        root=tk.Tk()
        root.withdraw()
        root.report_callback_exception=lambda *x: errors.append(traceback.format_exception(*x))
        worker=scope.Worker()
        ui=Scope(root,worker)
        root.geometry("1160x760+7000+4000")
        root.attributes("-alpha",0.01)
        root.deiconify()
        try:
            exercise()
        finally:
            ui.close()
            worker.thread.join(2)
        assert not worker.thread.is_alive()
        assert not errors,errors
        print("PASS Tk workflow, offline only")
