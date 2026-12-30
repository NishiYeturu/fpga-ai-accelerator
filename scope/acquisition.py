"""Scope records, FPGA protocol, trigger and waveform measurements. Standard library."""
from dataclasses import dataclass
from functools import reduce
from math import ceil, pi, sin, sqrt
from operator import xor
from statistics import median
import struct
import csv

N = 512
BASE_RATE = 100_000_000 / 130
RATES = tuple(BASE_RATE / (4**n) for n in range(5))
SOURCES = ("XADC", "Sine", "Square", "Triangle", "Sawtooth", "Late pulse", "UART RX",
           "Lab sine", "Lab spike", "Lab missing pulse", "Lab excess noise",
           "Lab clipping", "Lab timing shift", "Lab square")
HINT = "Program basys3_ai.bit, tap Up and close any other serial app."
PRE = (128, 256, 384)
UART_RATE = 10_000_000


@dataclass(frozen=True)
class Trigger:
    level: int = 2048
    falling: bool = False
    pre: int = 256
    byte: int = 0x55

    def __post_init__(self):
        if (type(self.level) is not int or not 0 <= self.level <= 4095 or
                type(self.pre) is not int or self.pre not in PRE or
                type(self.falling) is not bool or
                type(self.byte) is not int or not 0 <= self.byte <= 255):
            raise ValueError("Invalid edge, pre-trigger length, trigger level or UART byte.")

    def crossed(self, prev, now):
        return prev > self.level >= now if self.falling else prev < self.level <= now


def internal(source):
    """Expected demo records from the RTL generator. No analog voltage is generated."""
    if source not in (1, 2, 3, 4):
        raise ValueError("Choose one of the four built-in waveforms.")
    row = []
    for k in range(64):
        row.append((round(2048 + 1200*sin(2*pi*k/64)),
                    3248 if k < 32 else 848, 848 + 75*min(k, 64-k), 848 + 38*k)[source-1])
    return row * (N//64)


def framed(payload):
    return payload + bytes([reduce(xor, payload)])


def transact(exchange, payload, length, header):
    answer = exchange(framed(payload), length)
    if len(answer) != length or answer[0] != header or reduce(xor, answer):
        raise ValueError(f"Invalid reply or timeout ({len(answer)}/{length} bytes). {HINT}")
    return answer


def capture(exchange, source, rate_id):
    if source not in range(5) or rate_id not in range(5):
        raise ValueError("Unsupported input or timebase.")
    request = bytes((0xc5, source, rate_id))
    data = transact(exchange, request, 2*N+4, 0x5c)
    if data[1:3] != request[1:]:
        raise ValueError("Capture settings mismatch. " + HINT)
    codes = list(struct.unpack_from("<512H", data, 3))
    if max(codes) > 4095:
        raise ValueError("Capture outside 12-bit range.")
    return codes


def preview(source, cfg):
    """Sample the same 512-word ring and finite arming window as the FPGA."""
    if source == 0:
        raise ValueError("External capture requires an FPGA.")
    periodic = internal(source) if source <= 4 else None
    ring = [0]*N
    stop = None
    arm = 450 if source == 6 else cfg.pre
    i = 0
    while True:
        if source == 6:
            # The sampler starts near the middle of the command's stop bit.
            # Five 0xFF frames provide history, then one test byte and idle.
            slot, offset = divmod(i-5, 100)
            bit = offset//10
            byte = 255 if slot < 5 else cfg.byte
            high = slot < 0 or slot > 5 or ((byte << 1 | 512) >> bit) & 1
            code = 4095 if high else 0
        elif source == 5:
            code = 3072 if 700 <= i <= 711 else 1024
        else:
            code = periodic[i % 64]
        ring[i % N] = code
        if stop is None and i >= arm and cfg.crossed(ring[(i-1) % N], code):
            stop = i + N - 1 - cfg.pre
        if i == stop or (stop is None and i == 1023):
            head = (i+1) % N
            return ring[head:] + ring[:head], stop is not None
        i += 1


def triggered_capture(exchange, source, rate_id, cfg):
    if not isinstance(cfg, Trigger):
        raise ValueError("A Trigger is required.")
    if source == 6 and (rate_id != 0 or not cfg.falling or cfg.level != 2048):
        raise ValueError("UART RX uses rate 0 and a falling edge at code 2048.")
    if exchange is None:
        return preview(source, cfg)
    header = struct.pack("<5BH", 0xC6, source, rate_id, cfg.falling, PRE.index(cfg.pre), cfg.level)
    packet = framed(header)
    if source == 6:
        # One WriteFile call keeps the command, training bytes and stimulus together.
        packet += b"\xff"*5 + bytes([cfg.byte])
    data = exchange(packet, 2*N+9)
    if (len(data) != 2*N+9 or data[0] != 0x5D or reduce(xor, data)
            or data[1:7] != header[1:] or data[7] > 1):
        raise ValueError(f"Invalid trigger reply ({len(data)}/{2*N+9} bytes). {HINT}")
    codes = list(struct.unpack_from("<512H", data, 8))
    if max(codes) > 4095 or (source == 6 and any(v not in (0, 4095) for v in codes)):
        raise ValueError("Illegal sample code for this input.")
    hit = bool(data[7])
    if hit and not cfg.crossed(codes[cfg.pre-1], codes[cfg.pre]):
        raise ValueError("Missing edge at the FPGA trigger position. " + HINT)
    return codes, hit


def uart_bits(codes, start):
    """Majority vote at samples 4, 5, 6 of each 10-sample bit cell."""
    return tuple(int(sum(codes[i+4:i+7]) >= 2*4095)
                 for i in range(start, start+100, 10))


def decode_uart(codes, start):
    if start is None or start < 1 or start+100 > len(codes):
        return None
    bits = uart_bits(codes, start)
    if codes[start-1] != 4095 or codes[start] or bits[0] or not bits[9]:
        return None
    return sum(b << i for i,b in enumerate(bits[1:9]))


def infer(exchange, x):
    if len(x) != 64 or any(type(v) is not int or not 0 <= v <= 16 for v in x):
        raise ValueError("Input needs 64 integer samples between 0 and 16.")
    data = transact(exchange, b"\xe1"+bytes(x), 45, 0x61)
    cycles, label, *scores = struct.unpack_from("<HB10i", data, 1)
    if cycles != 1656 or label >= 4 or scores.index(max(scores)) != label:
        raise ValueError("Unexpected network response. " + HINT)
    return label, scores, cycles


def edges(values, level, hysteresis, falling=False):
    """Fractional mid-level crossings, accepted only after clearing a Schmitt band."""
    sign = -1 if falling else 1
    out = []
    prev = sign*(values[0]-level)
    armed = prev <= -hysteresis
    crossing = None
    for i in range(1, len(values)):
        value = sign*(values[i]-level)
        if value <= -hysteresis:
            armed, crossing = True, None
        if armed and prev < 0 <= value:
            crossing = i-1 + (-prev)/(value-prev)
        if armed and value >= hysteresis and crossing is not None:
            out.append(crossing)
            armed, crossing = False, None
        prev = value
    return out


@dataclass
class Measurements:
    pp: float
    avg: float
    rms: float
    mid: float
    near_rail: bool
    freq: float | None = None
    period: float | None = None
    x: list | None = None
    issue: str = ""
    scatter: float | None = None


def interpolate(values, t):
    i = min(max(int(t), 0), len(values)-2)
    return values[i]+(values[i+1]-values[i])*(t-i)


def fitted_period(times):
    """Slope of crossing time against cycle index, measured in samples."""
    center = (len(times)-1)/2
    return sum((i-center)*t for i,t in enumerate(times))/sum(
        (i-center)**2 for i in range(len(times)))


def measure(codes, rate):
    """Use measured edges only. No source ID or generator settings enter inference."""
    if len(codes) != N or min(codes)<0 or max(codes)>4095 or not rate>0:
        raise ValueError("Invalid record.")
    ordered = sorted(codes)
    bottom, top = ordered[0], ordered[-1]
    lo, hi = ordered[10], ordered[-11]
    span = hi-lo
    mid = (lo+hi)/2
    m = Measurements((top-bottom)/4096, sum(codes)/N/4096,
                     sqrt(sum(v*v for v in codes)/N)/4096, mid,
                     bottom <= 2 or top >= 4093)
    def reject(reason):
        m.issue = reason
        return m
    if span < 40:
        return reject("Low swing / DC")
    crossings = edges(codes, mid, span*0.14)
    if len(crossings) < 3:
        return reject("Need more cycles")
    deltas = [b-a for a,b in zip(crossings, crossings[1:])]
    p = median(deltas)
    if p < 2 or max(abs(d-p) for d in deltas) > max(1.3, 0.18*p):
        return reject("Unstable period")
    # A noisy ramp has a shallow crossing on one slope and a steep edge on
    # the other. Use a robust estimate across both slopes and three levels.
    periods = [fitted_period(crossings)]
    for fraction in (.35,.50,.65):
        for falling in (False,True):
            if not falling and fraction == .50:
                continue
            times = edges(codes, lo+fraction*span, span*.14, falling)
            if len(times) >= 3 and all(abs(b-a-p) <= max(1.3,.18*p)
                                      for a,b in zip(times,times[1:])):
                periods.append(fitted_period(times))
    p = median(periods)
    m.period, m.freq = p, rate/p
    if p < 16:
        return reject("Increase sample rate")
    # Align at the first sample above the rising midpoint and average cycles.
    # For a discontinuity, keeping the sample to the right preserves the edge.
    rows = []
    for a, b in zip(crossings,crossings[1:]):
        times = [ceil(a-1e-8) + (b-a)*j/64 for j in range(64)]
        if times[-1] <= N-1:
            rows.append([interpolate(codes,t) for t in times])
    if len(rows) < 2:
        return reject("Need more cycles")
    avg = [sum(col)/len(col) for col in zip(*rows)]
    residual = sqrt(sum((v-u)**2 for r in rows for v,u in zip(r,avg))/(64*len(rows)))
    m.scatter = residual/span
    if m.scatter > 0.15:
        return reject("Poor repeatability")
    m.x = [min(16,max(0,round(16*(v-lo)/span))) for v in avg]
    return m


def window(codes, count, level, falling=False):
    """Pick a viewport with the first available trigger at 20 percent of its width."""
    if not 2 <= count <= N:
        raise ValueError("Invalid viewport.")
    pre = count//5
    triggers = edges(codes, level, max(3,(max(codes)-min(codes))*0.045), falling)
    for t in triggers:
        start = round(t)-pre
        if 0 <= start <= N-count:
            return start, t
    return 0, None


@dataclass
class Record:
    source: int
    rate_id: int
    backend: str
    codes: list
    metrics: Measurements | None
    label: str | None
    scores: list | None
    cycles: int | None
    trigger: Trigger | None = None
    hit: bool | None = None
    decoded: int | None = None

    @property
    def trigger_index(self):
        return self.trigger.pre if self.hit else None

    @property
    def rate(self):
        return UART_RATE if self.source == 6 else RATES[self.rate_id]


def collect(source, rate_id, exchange=None, port=None, trigger=None):
    import model
    if (type(source) is not int or source not in range(7) or
            type(rate_id) is not int or rate_id not in range(len(RATES))):
        raise ValueError("Unsupported input or timebase.")
    backend = "CPU preview" if exchange is None else "FPGA " + str(port or "")
    hit = decoded = None
    if trigger is not None:
        codes, hit = triggered_capture(exchange, source, rate_id, trigger)
    elif exchange is None:
        codes = internal(source)
    else:
        codes = capture(exchange, source, rate_id)
    if source == 6:
        decoded = decode_uart(codes, trigger.pre if hit else None)
        m = None  # A logic probe has no analog voltage or waveform inference.
    else:
        m = measure(codes, RATES[rate_id])
    label = logits = cycles = None
    if source <= 4 and m.x is not None:
        if exchange is None:
            logits = list(model.scores(m.x))
            winner = logits.index(max(logits))
        else:
            winner, logits, cycles = infer(exchange, m.x)
        label = model.CLASS_NAMES[winner]
    return Record(source,rate_id,backend,codes,m,label,logits,cycles,trigger,hit,decoded)


def board_check(exchange, port, report=None):
    """Check the legacy engine, wraparound, a missed edge and the actual RX path."""
    import model
    for src in range(1,5):
        rec = collect(src, 1, exchange, port)
        if rec.codes != internal(src):
            raise ValueError(f"Unexpected {SOURCES[src]} samples. {HINT}")
        if rec.metrics.x is None or rec.scores != list(model.scores(rec.metrics.x)):
            raise ValueError("FPGA scores disagree with the waveform model. "+HINT)
        if rec.label != SOURCES[src]:
            raise ValueError(f"Expected {SOURCES[src]}, got {rec.label}.")
        if report:
            report(f"PASS  {rec.label:<10}  512 exact samples   10 exact scores   "
                   f"{rec.metrics.freq:.2f} Hz   {rec.cycles} inference clocks")
    for cfg in (Trigger(pre=128), Trigger(falling=True, pre=384), Trigger(level=3500)):
        rec = collect(5, 0, exchange, port, cfg)
        expected = collect(5, 0, trigger=cfg)
        if rec.codes != expected.codes or rec.hit != expected.hit:
            raise ValueError(f"Pulse test failed at pre={cfg.pre}. {HINT}")
    if report:
        report("PASS  Late pulse, both edges after buffer wrap and no-edge timeout")
    for byte in (0x55, 0x41):
        rec = collect(6, 0, exchange, port, Trigger(falling=True, byte=byte))
        if rec.decoded != byte:
            got = "timeout" if not rec.hit else ("invalid 8N1 frame" if rec.decoded is None
                                               else f"0x{rec.decoded:02X}")
            raise ValueError(f"UART RX test sent 0x{byte:02X}, saw {got}. Retry the connection. {HINT}")
        if report:
            report(f"PASS  UART RX decoded 0x{byte:02X} ({chr(byte)}) from 10 MS/s samples")


def save_csv(rec, path):
    with open(path, "x", encoding="utf-8", newline="") as f:
        out = csv.writer(f)
        out.writerow(["index","time_s","code_12bit","nominal_v","sample_rate_hz",
                      "backend","source","predicted_shape","frequency_hz","peak_to_peak_v",
                      "mean_v","rms_v","near_rail","inference_cycles","issue","cycle_scatter_fraction",
                      "trigger_time_s","trigger_index","hit","pre_samples","edge","level_code",
                      "logic","uart_byte","sent_byte"])
        m = rec.metrics
        cfg, tr = rec.trigger, rec.trigger_index
        uart = rec.source == 6
        edge = ("falling" if cfg.falling else "rising") if cfg else None
        stats = [m.freq,m.pp,m.avg,m.rms,m.near_rail,rec.cycles,m.issue,m.scatter] if m else [None]*8
        for i, value in enumerate(rec.codes):
            out.writerow([i, i/rec.rate, value, None if uart else value/4096,rec.rate,rec.backend,
                          SOURCES[rec.source],rec.label,*stats,
                          (i-tr)/rec.rate if tr is not None else None,tr,rec.hit,
                          cfg.pre if cfg else None,edge,cfg.level if cfg else None,
                          int(bool(value)) if uart else None,rec.decoded,cfg.byte if uart else None])
