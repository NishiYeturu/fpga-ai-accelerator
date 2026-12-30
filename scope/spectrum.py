"""512-point real-input spectrum, computed on the PC using the standard library."""
import cmath
import csv
from dataclasses import dataclass
import math

from acquisition import N, SOURCES


WINDOWS = {
    "Rectangular": (1.0,) * N,
    "Hann": tuple(0.5 - 0.5*math.cos(math.tau*i/N) for i in range(N)),
}

# The input is always a complete power-of-two record. Build the plan once.
_BITS = N.bit_length()-1
_ORDER = tuple(int(f"{i:0{_BITS}b}"[::-1], 2) for i in range(N))
_ROOTS = tuple(cmath.exp(-1j * math.tau * i / N) for i in range(N//2))


def _fft(samples):
    """Forward radix-2 transform with in-place butterfly updates."""
    values = [samples[i] for i in _ORDER]
    size = 2
    while size <= N:
        half = size//2
        stride = N//size
        for start in range(0, N, size):
            for j in range(half):
                i = start+j
                even = values[i]
                odd = values[i+half]*_ROOTS[j*stride]
                values[i], values[i+half] = even+odd, even-odd
        size *= 2
    return values[:N//2+1]


@dataclass(frozen=True)
class Spectrum:
    amplitudes: tuple[float, ...]
    bin_hz: float
    mean_v: float
    peak_bin: int | None
    window: str

    @property
    def peak_hz(self):
        return self.peak_bin*self.bin_hz if self.peak_bin is not None else None

    @property
    def peak_v(self):
        return self.amplitudes[self.peak_bin] if self.peak_bin is not None else 0.0


def analyze(codes, rate, window="Rectangular"):
    """AC amplitude vs frequency. The input codes represent nominal volts × 4096."""
    if (not isinstance(codes, (list, tuple)) or len(codes) != N
            or any(type(x) is not int or not 0 <= x < 4096 for x in codes)):
        raise ValueError(f"Expected {N} integer samples in [0, 4095].")
    if type(rate) not in (float, int) or not math.isfinite(rate) or rate <= 0:
        raise ValueError("A finite positive sample rate is required.")
    if not isinstance(window, str) or window not in WINDOWS:
        raise ValueError("Select the Rectangular or Hann window.")
    weights = WINDOWS[window]
    mean_code = sum(codes)/N
    bins = _fft([(code-mean_code)*weight for code,weight in zip(codes,weights)])
    # Divide by the sum of window weights for unity coherent gain. Each
    # positive-frequency bin has a negative-frequency partner except Nyquist.
    divisor = 4096.0*sum(weights)
    amplitudes = [2*abs(z)/divisor for z in bins]
    amplitudes[0] = 0.0
    amplitudes[-1] *= 0.5
    peak = max(range(1, len(amplitudes)), key=amplitudes.__getitem__)
    return Spectrum(tuple(amplitudes), rate/N, mean_code/4096,
                    peak if amplitudes[peak] > 0 else None, window)


def db(peak_v):
    """Voltage level relative to 1 V peak. No logarithm is defined at zero."""
    return 20*math.log10(peak_v) if peak_v > 0 else None


def check_demos(exchange, port, report=None):
    """Request two internal waveforms and check their measured AC peaks on the PC."""
    from acquisition import Trigger, collect
    for source in (1, 2):
        rec = collect(source, 1, exchange=exchange, port=port, trigger=Trigger(pre=128))
        spec = analyze(rec.codes, rec.rate)
        # Exactly eight cycles in the capture. The discrete square wave's
        # 3rd and 5th harmonics are close to 1/3 and 1/5 of the strongest line.
        if not rec.hit or rec.label != SOURCES[source] or spec.peak_bin != 8:
            raise ValueError(f"Unexpected triggered {SOURCES[source]} record on {port}.")
        ref = (1200/4096, 0, 0) if source == 1 else (0.37317, 0.12479, 0.07536)
        for k, expected in zip((8,24,40),ref):
            if abs(spec.amplitudes[k]-expected)>0.0001:
                raise ValueError(f"Unexpected {SOURCES[source]} magnitude in bin {k}.")
        if report:
            report(f"PASS  {SOURCES[source]:<10}  {rec.backend} capture, host FFT   "
                   f"{spec.peak_hz:.3f} Hz   {spec.peak_v:.5f} V peak   "
                   f"3rd {spec.amplitudes[24]:.5f} V   5th {spec.amplitudes[40]:.5f} V")


def save_spectrum(record, spectrum, path):
    """Export all nonnegative bins, independent of display span and dB floor."""
    with open(path, "x", newline="", encoding="utf-8") as stream:
        out = csv.writer(stream)
        out.writerow(["bin", "frequency_hz", "amplitude_v_peak", "db_re_1_v_peak",
                      "mean_v", "sample_rate_hz", "fft_points", "window", "source",
                      "acquisition", "fft_backend", "trigger_index", "trigger_hit"])
        for k, v in enumerate(spectrum.amplitudes):
            out.writerow([k, k*spectrum.bin_hz, v, db(v), spectrum.mean_v, record.rate,
                          N, spectrum.window, SOURCES[record.source], record.backend,
                          "CPU", record.trigger_index, record.hit])
